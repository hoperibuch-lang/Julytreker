"""База данных. SQLite по умолчанию, PostgreSQL — сменой DATABASE_URL."""
from datetime import date, datetime, timezone

from sqlalchemy import BigInteger, Date, DateTime, Float, ForeignKey, String, UniqueConstraint, delete, event, func, select, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def now() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    reminder_on: Mapped[bool] = mapped_column(default=False)
    reminder_time: Mapped[str] = mapped_column(String(5), default="19:00")
    reminded_on: Mapped[date | None] = mapped_column(Date)
    screen_id: Mapped[int | None] = mapped_column(BigInteger)      # последнее сообщение-экран
    last_day: Mapped[date | None] = mapped_column(Date)            # где остановились в тренировке
    last_exercise: Mapped[int] = mapped_column(default=0)


class Run(Base):
    """Одно прохождение программы. При рестарте создаётся новое, старое остаётся в истории."""
    __tablename__ = "runs"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), index=True)
    start: Mapped[date] = mapped_column(Date)      # понедельник первой недели
    joined: Mapped[date] = mapped_column(Date)     # до этого дня пропуски не считаются
    active: Mapped[bool] = mapped_column(default=True)


class Log(Base):
    """Отметка о занятии. Один день — не больше одной записи."""
    __tablename__ = "workout_logs"
    __table_args__ = (UniqueConstraint("run_id", "day"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id"), index=True)
    day: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(10))   # done | missed
    workout_id: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(80))    # снимок: история не меняется при правке расписания
    duration: Mapped[str] = mapped_column(String(40), default="")
    kind: Mapped[str] = mapped_column(String(10))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Measurement(Base):
    __tablename__ = "measurements"
    __table_args__ = (UniqueConstraint("user_id", "metric", "day"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.id"), index=True)
    metric: Mapped[str] = mapped_column(String(10))
    day: Mapped[date] = mapped_column(Date)
    value: Mapped[float] = mapped_column(Float)


class MediaCache(Base):
    """file_id картинок, уже загруженных в Telegram."""
    __tablename__ = "media_cache"
    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    file_id: Mapped[str] = mapped_column(String(300))


class Storage:
    def __init__(self, url: str):
        self.engine = create_async_engine(url, pool_pre_ping=True)
        self.session = async_sessionmaker(self.engine, expire_on_commit=False)
        self.is_sqlite = self.engine.dialect.name == "sqlite"
        self._insert = sqlite.insert if self.is_sqlite else postgresql.insert
        if self.is_sqlite:
            @event.listens_for(self.engine.sync_engine, "connect")
            def pragmas(conn, _):
                cur = conn.cursor()
                cur.execute("PRAGMA journal_mode=WAL")
                cur.execute("PRAGMA foreign_keys=ON")
                cur.execute("PRAGMA busy_timeout=5000")
                cur.close()

    async def create(self) -> None:
        """Создаёт недостающие таблицы; существующие данные не трогает."""
        async with self.engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    async def close(self) -> None:
        await self.engine.dispose()

    async def _upsert(self, model, keys: dict, values: dict) -> None:
        q = self._insert(model).values(**keys, **values)
        q = q.on_conflict_do_update(index_elements=list(keys), set_=values)
        async with self.session.begin() as s:
            await s.execute(q)

    # --- пользователь и программа
    async def user(self, uid: int) -> User | None:
        async with self.session() as s:
            return await s.get(User, uid)

    async def add_user(self, uid: int) -> User:
        async with self.session.begin() as s:
            await s.execute(self._insert(User).values(id=uid, last_exercise=0, reminder_on=False,
                            reminder_time="19:00", created_at=now()).on_conflict_do_nothing())
        return await self.user(uid)

    async def set_user(self, uid: int, **values) -> None:
        async with self.session.begin() as s:
            await s.execute(update(User).where(User.id == uid).values(**values))

    async def run(self, uid: int) -> Run | None:
        async with self.session() as s:
            q = select(Run).where(Run.user_id == uid, Run.active).order_by(Run.id.desc()).limit(1)
            return await s.scalar(q)

    async def new_run(self, uid: int, start: date, joined: date) -> Run:
        """Начать программу. Прохождение без отметок заменяется, с отметками — уходит в историю."""
        async with self.session.begin() as s:
            for old in (await s.scalars(select(Run).where(Run.user_id == uid, Run.active))).all():
                if await s.scalar(select(func.count(Log.id)).where(Log.run_id == old.id)):
                    old.active = False
                else:
                    await s.delete(old)
            await s.flush()
            run = Run(user_id=uid, start=start, joined=joined, active=True)
            s.add(run)
            await s.execute(update(User).where(User.id == uid).values(last_day=None, last_exercise=0))
        return run

    async def logs(self, run_id: int) -> list[Log]:
        async with self.session() as s:
            return list(await s.scalars(select(Log).where(Log.run_id == run_id)))

    async def set_log(self, run_id: int, day: date, status: str, workout_id: str, title: str, duration: str, kind: str) -> None:
        await self._upsert(Log, dict(run_id=run_id, day=day), dict(
            status=status, workout_id=workout_id, title=title, duration=duration, kind=kind, updated_at=now()))

    async def clear_log(self, run_id: int, day: date) -> None:
        async with self.session.begin() as s:
            await s.execute(delete(Log).where(Log.run_id == run_id, Log.day == day))

    async def history(self, uid: int, offset: int, limit: int) -> tuple[list[Log], int]:
        """Выполненные занятия за все прохождения, новые сверху."""
        where = (Run.user_id == uid, Log.status == "done")
        async with self.session() as s:
            total = await s.scalar(select(func.count(Log.id)).join(Run, Run.id == Log.run_id).where(*where))
            q = select(Log).join(Run, Run.id == Log.run_id).where(*where)
            rows = await s.scalars(q.order_by(Log.day.desc(), Log.id.desc()).offset(offset).limit(limit))
            return list(rows), total

    # --- замеры
    async def measurements(self, uid: int) -> dict[str, list[tuple[date, float]]]:
        async with self.session() as s:
            rows = await s.scalars(select(Measurement).where(Measurement.user_id == uid).order_by(Measurement.day))
            out: dict[str, list[tuple[date, float]]] = {}
            for m in rows:
                out.setdefault(m.metric, []).append((m.day, m.value))
            return out

    async def set_measurement(self, uid: int, metric: str, day: date, value: float) -> None:
        await self._upsert(Measurement, dict(user_id=uid, metric=metric, day=day), dict(value=value))

    async def drop_last_measurement(self, uid: int, metric: str) -> None:
        async with self.session.begin() as s:
            last = await s.scalar(select(Measurement).where(Measurement.user_id == uid, Measurement.metric == metric)
                                  .order_by(Measurement.day.desc()).limit(1))
            if last:
                await s.delete(last)

    # --- напоминания
    async def reminder_users(self, today: date, time: str) -> list[User]:
        async with self.session() as s:
            q = select(User).where(User.reminder_on, User.reminder_time <= time,
                                   (User.reminded_on.is_(None)) | (User.reminded_on != today))
            return list(await s.scalars(q))

    # --- file_id
    async def file_id(self, key: str) -> str | None:
        async with self.session() as s:
            row = await s.get(MediaCache, key)
            return row.file_id if row else None

    async def set_file_id(self, key: str, file_id: str | None) -> None:
        if file_id:
            await self._upsert(MediaCache, dict(key=key), dict(file_id=file_id))
        else:
            async with self.session.begin() as s:
                await s.execute(delete(MediaCache).where(MediaCache.key == key))
