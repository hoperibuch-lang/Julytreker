# Мой фитнес-трекер

Telegram-бот для домашних тренировок на 12 недель. Python, aiogram 3, SQLite.

## 1. Создать бота в Telegram

1. Открой [@BotFather](https://t.me/BotFather) и отправь `/newbot`.
2. Введи название, например «Мой фитнес-трекер».
3. Введи имя пользователя. Оно должно заканчиваться на `bot`, например `anna_fit_bot`.
4. BotFather пришлёт токен вида `123456789:AA...`. Это пароль от бота: никому его не показывай. Если токен утёк, отправь `/revoke` и получи новый.

По желанию: `/setuserpic` — аватар, `/setdescription` — описание.

## 2. Запустить на своём компьютере

Нужен Python 3.11 или новее ([python.org](https://www.python.org/downloads/); в Windows при установке отметь «Add Python to PATH»). Открой терминал в папке проекта.

**Windows**

```
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env
notepad .env
.venv\Scripts\python -m bot
```

**macOS и Linux**

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
nano .env
.venv/bin/python -m bot
```

В `.env` вставь токен после `BOT_TOKEN=`, без пробелов и кавычек. Когда в терминале появится «Бот @... запущен», открой его в Telegram и нажми «Начать». Остановить: `Ctrl+C`.

База `data/fitness.db` создаётся сама при первом запуске.

### Настройки в `.env`

| Параметр | Что делает |
|---|---|
| `BOT_TOKEN` | Токен от BotFather. Обязателен. |
| `ADMIN_IDS` | Кто может редактировать контент. Отправь боту `/admin`, он покажет твой ID. |
| `ALLOWED_USER_IDS` | Кому доступен бот. Пусто — всем, кто его найдёт. У каждого свой прогресс. |
| `TIMEZONE` | Часовой пояс для «сегодня» и напоминаний, например `Europe/Minsk`. |
| `DATABASE_URL` | База данных. По умолчанию SQLite. |

После изменения `.env` перезапусти бота.

## 3. Менять контент

**В Telegram.** Впиши свой ID в `ADMIN_IDS`, перезапусти бота и отправь `/admin`. Там можно менять названия, технику, подходы, повторения, фото, расписание и информационные карточки. Перезапуск после этого не нужен.

**В файлах.** Всё лежит в папке `content`:

- `workouts.json` — тренировки и упражнения;
- `schedule.json` — расписание, дни с понедельника по воскресенье;
- `articles.json` — информационные карточки;
- `texts.json` — приветствие и другие тексты;
- `images/` — картинки (JPG или PNG до 10 МБ, лучше 1280×960).

После правки нажми в `/admin` «Перечитать JSON-файлы». Если в файле ошибка, бот назовёт место и продолжит работать со старой версией. При правках через Telegram прошлая версия файла сохраняется рядом с расширением `.bak`.

Новое упражнение добавляется в `workouts.json`: скопируй соседний блок `{...}`, задай новый `id` и имя картинки.

## 4. Круглосуточная работа на сервере

Подойдёт самый простой VPS с Ubuntu 24.04 и 1 ГБ памяти. Сначала проверь, что с сервера доступен Telegram: `curl -I https://api.telegram.org`. Белый IP, домен и открытые порты не нужны.

Один токен — один запущенный бот. Перед запуском на сервере останови бота на компьютере.

### Вариант А. systemd

Скопируй папку проекта на сервер (команда выполняется на твоём компьютере):

```
scp -r fitness_bot root@АДРЕС_СЕРВЕРА:/opt/fitness_bot
```

На сервере:

```
apt update && apt install -y python3-venv
useradd --system --home /opt/fitness_bot fitbot
cd /opt/fitness_bot
rm -rf .venv && python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
[ -f .env ] || cp .env.example .env
nano .env
chown -R fitbot:fitbot /opt/fitness_bot && chmod 600 .env
cp deploy/fitness-bot.service /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now fitness-bot
```

Бот сам запустится после сбоя и перезагрузки сервера.

- Состояние: `systemctl status fitness-bot`
- Журнал: `journalctl -u fitness-bot -f`
- Перезапуск: `systemctl restart fitness-bot`

### Вариант Б. Docker

```
cp .env.example .env
nano .env
docker compose up -d --build
docker compose logs -f
```

## 5. Резервные копии

В копию входят база с отметками и замерами, контент и картинки. Токена в ней нет: `.env` сохрани отдельно.

- **Из Telegram:** `/admin` → «Скачать резервную копию».
- **На сервере:** `.venv/bin/python -m bot.backup`. Архив появится в `backups`, хранятся последние 14. Бота останавливать не нужно.
- **Каждый день в 4:00** (`crontab -u fitbot -e`):

```
0 4 * * * cd /opt/fitness_bot && .venv/bin/python -m bot.backup
```

- **В Docker:** `docker compose exec bot python -m bot.backup`

Время от времени скачивай архив с сервера: копия на том же диске не спасёт, если сервер пропадёт.

**Восстановить:**

1. Останови бота: `systemctl stop fitness-bot`.
2. Удали `data/fitness.db-wal` и `data/fitness.db-shm`, если они есть.
3. Распакуй архив в папку проекта с заменой файлов: `unzip -o backups/fitness-ДАТА.zip`.
4. Верни права и запусти: `chown -R fitbot:fitbot . && systemctl start fitness-bot`.

## 6. Переход на PostgreSQL

1. `pip install asyncpg`
2. В `.env`: `DATABASE_URL=postgresql+asyncpg://user:password@localhost/fitness`
3. Перезапусти бота: таблицы создадутся сами.

Старые данные из SQLite сами не переносятся. Базу PostgreSQL сохраняй через `pg_dump`: встроенная копия в этом случае содержит только контент.

## Как устроена программа

- Недели идут по календарю, с понедельника. Пропуск ничего не сдвигает и не обнуляет.
- Если начать в середине недели, прошедшие дни не считаются пропущенными.
- Отметить можно любой прошедший день и любой день текущей недели.
- «Начать заново» открывает новые 12 недель. Прошлые занятия и замеры остаются.
- Регулярность — доля выполненных занятий среди выполненных и пропущенных.

## Структура

```
bot/
  __main__.py       запуск, доступ, обработка ошибок
  config.py         настройки из .env
  content.py        чтение, проверка и сохранение JSON
  db.py             таблицы и запросы
  program.py        недели, статусы, статистика
  render.py         картинки: неделя, календарь, графики
  screens.py        тексты и кнопки экранов
  ui.py             отправка и обновление сообщений, кэш file_id
  reminders.py      напоминания
  backup.py         резервные копии
  handlers/user.py  действия пользователя
  handlers/admin.py редактор /admin
content/            тренировки, расписание, карточки, картинки
assets/fonts/       шрифт Manrope (лицензия OFL)
scripts/            генератор иллюстраций, для работы бота не нужен
deploy/             служба systemd
tests/              автотесты
data/               база, создаётся при запуске
```

## Проверка после изменений в коде

```
pip install -r requirements-dev.txt
python -m pytest
```

## Если что-то не работает

- **«Telegram не принял токен»** — проверь `BOT_TOKEN` в `.env`.
- **«Conflict: terminated by other getUpdates request»** — бот запущен где-то ещё с тем же токеном. Оставь один.
- **«Нет связи с Telegram»** — с компьютера или сервера недоступен `api.telegram.org`.
- **Не приходят напоминания** — проверь, что они включены, верен `TIMEZONE`, а занятие на сегодня ещё не отмечено.
