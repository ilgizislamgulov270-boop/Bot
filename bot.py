import sqlite3
from aiogram import Bot, Dispatcher, types
from aiogram.utils import executor
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
import datetime

TOKEN = "8389547267:AAGK2dtAvt5EaMeAQ4S9qB8albl6FhjL2qs"       # вставь токен
GROUP_ID = -1002458389838 # ID рабочей группы
ADMIN_ID = 8224672811       # твой Telegram ID

bot = Bot(token=TOKEN, parse_mode="HTML")
dp = Dispatcher(bot)

# подключение к SQLite
conn = sqlite3.connect("queue.db")
cur = conn.cursor()

# таблица очереди
cur.execute("""
CREATE TABLE IF NOT EXISTS queue (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    username TEXT,
    number TEXT,
    status TEXT,
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
)
""")

# таблица истории статусов
cur.execute("""
CREATE TABLE IF NOT EXISTS status_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    queue_id INTEGER,
    user_id INTEGER,
    username TEXT,
    number TEXT,
    status TEXT,
    changed_at DATETIME DEFAULT CURRENT_TIMESTAMP
)
""")
conn.commit()

# флаг активности
is_active = True


# --- Команда /sumbit ---
@dp.message_handler(commands=['sumbit'])
async def cmd_submit(message: types.Message):
    if not is_active:
        await message.answer("🚫 Приём номеров временно остановлен админом.")
        return

    kb = InlineKeyboardMarkup().add(
        InlineKeyboardButton("8$ БезХолд", callback_data="bez_hold")
    )
    await message.answer(
        "Выберите отдел\n\n• 000$ б\n[[мин — 000$\n\nОтвяз номеров — без выплаты ⚠️",
        reply_markup=kb
    )


# --- Обработка кнопки ---
@dp.callback_query_handler(lambda c: c.data == "bez_hold")
async def process_bez_hold(callback: types.CallbackQuery):
    await callback.message.answer(
        "Отвяз номеров — без выплаты ⚠️\n\n"
        "📱 Отправьте номера для раздела 8$ БезХолд:\n"
        "• По одному на строку\n"
        "• Форматы: +77990001234 / 87990001234\n"
        "• Для QR-кода добавьте 'qr': +772345234234 qr\n\n"
        "❗️ОТВЯЗ НОМЕРА – БЕЗ ВЫПЛАТЫ❗️"
    )


# --- Добавление номера ---
@dp.message_handler(lambda msg: msg.text and (msg.text.startswith("+7") or msg.text.startswith("87")))
async def handle_number(message: types.Message):
    global conn, cur
    if not is_active:
        await message.answer("🚫 Приём номеров временно остановлен.")
        return

    number = message.text.strip()
    username = message.from_user.username or str(message.from_user.id)

    cur.execute("INSERT INTO queue (user_id, username, number, status) VALUES (?, ?, ?, ?)",
                (message.from_user.id, username, number, None))
    conn.commit()

    await message.answer("✅ Ваш номер добавлен в очередь!")
    await bot.send_message(GROUP_ID, f"➕ Новый номер в очереди от @{username}\n<b>{number}</b>")


# --- Пользовательская команда /queue ---
@dp.message_handler(commands=['queue'])
async def cmd_queue(message: types.Message):
    cur.execute("SELECT id, number FROM queue WHERE user_id=? ORDER BY id", (message.from_user.id,))
    rows = cur.fetchall()
    if not rows:
        await message.answer("📭 У вас нет номеров в очереди.")
        return

    text = "📋 Ваша очередь:\n"
    for i, row in enumerate(rows, 1):
        text += f"{i}. {row[1]}\n"

    cur.execute("SELECT COUNT(*) FROM queue")
    total = cur.fetchone()[0]

    text += f"\nВсего номеров в очереди: {total}"
    await message.answer(text)


# --- Админ: выдать первый номер /number ---
@dp.message_handler(commands=['number'])
async def cmd_number(message: types.Message):
    if message.chat.id != GROUP_ID:
        return

    cur.execute("SELECT id, user_id, username, number FROM queue ORDER BY id LIMIT 1")
    row = cur.fetchone()
    if not row:
        await message.answer("📭 Очередь пуста.")
        return

    queue_id, user_id, username, number = row

    # сразу удаляем номер из очереди
    cur.execute("DELETE FROM queue WHERE id=?", (queue_id,))
    conn.commit()

    kb = InlineKeyboardMarkup(row_width=3).add(
        InlineKeyboardButton("✅ Встал", callback_data=f"ok_{queue_id}_{user_id}_{username}_{number}"),
        InlineKeyboardButton("⚠️ Ошибка", callback_data=f"err_{queue_id}_{user_id}_{username}_{number}"),
        InlineKeyboardButton("❌ Слет", callback_data=f"fail_{queue_id}_{user_id}_{username}_{number}")
    )
    await message.answer(f"🔢 Первый номер в очереди:\n<b>{number}</b>\nОт @{username}", reply_markup=kb)


# --- Обработка статусов ---
@dp.callback_query_handler(lambda c: c.data.startswith(("ok_", "err_", "fail_")))
async def process_status(callback: types.CallbackQuery):
    data = callback.data.split("_")
    status, queue_id, user_id, username, number = data[0], int(data[1]), int(data[2]), data[3], data[4]

    # пишем в историю
    cur.execute("INSERT INTO status_history (queue_id, user_id, username, number, status) VALUES (?, ?, ?, ?, ?)",
                (queue_id, user_id, username, number, status))
    conn.commit()

    if status == "ok":
        text = f"✅ Ваш номер {number} встал"
    elif status == "err":
        text = f"⚠️ Ваш номер {number} выдал ошибку"
    else:
        text = f"❌ Ваш номер {number} слетел"

    try:
        await bot.send_message(user_id, text)
    except:
        pass
    await callback.answer("Статус сохранён!")


# --- Админ: очистка очереди ---
@dp.message_handler(commands=['clear'])
async def cmd_clear(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        return
    cur.execute("DELETE FROM queue")
    conn.commit()
    await message.answer("🧹 Очередь полностью очищена.")


# --- Админ: стоп (переводим всё в 'Слет') ---
@dp.message_handler(commands=['stop'])
async def cmd_stop(message: types.Message):
    global is_active
    if message.from_user.id != ADMIN_ID:
        return

    is_active = False

    # Все активные номера -> "Слет"
    cur.execute("SELECT id, user_id, username, number FROM queue WHERE status IS NULL")
    rows = cur.fetchall()
    for row in rows:
        qid, uid, username, number = row
        cur.execute("INSERT INTO status_history (queue_id, user_id, username, number, status) VALUES (?, ?, ?, ?, ?)",
                    (qid, uid, username, number, "fail"))
        try:
            await bot.send_message(uid, f"❌ Ваш номер {number} слетел (бот остановлен админом)")
        except:
            pass
    cur.execute("DELETE FROM queue")
    conn.commit()

    await message.answer("⏸ Приём номеров остановлен.\n❌ Все номера в очереди переведены в статус 'Слет'.")


# --- Админ: старт ---
@dp.message_handler(commands=['gostart'])
async def cmd_gostart(message: types.Message):
    global is_active
    if message.from_user.id != ADMIN_ID:
        return
    is_active = True
    await message.answer("▶️ Приём номеров возобновлён.")


# --- Админ: отчёт за день ---
@dp.message_handler(commands=['admin'])
async def cmd_admin(message: types.Message):
    if message.from_user.id != ADMIN_ID:
        return

    today = datetime.date.today().isoformat()

    # Считаем статистику
    cur.execute("SELECT status, COUNT(*) FROM status_history WHERE DATE(changed_at)=? GROUP BY status", (today,))
    stats = {row[0]: row[1] for row in cur.fetchall()}

    total_ok = stats.get("ok", 0)
    total_err = stats.get("err", 0)
    total_fail = stats.get("fail", 0)

    # Подробная история
    cur.execute("SELECT number, username, status, changed_at FROM status_history WHERE DATE(changed_at)=?", (today,))
    rows = cur.fetchall()

    text = f"📊 Отчёт за {today}:\n\n"
    text += f"✅ Встал: {total_ok}\n"
    text += f"⚠️ Ошибка: {total_err}\n"
    text += f"❌ Слет: {total_fail}\n"
    text += f"📌 Всего обработано: {total_ok + total_err + total_fail}\n\n"

    if not rows:
        text += "📭 Сегодня номеров не было."
    else:
        for row in rows:
            number, username, status, created = row
            status_emoji = "✅" if status == "ok" else "⚠️" if status == "err" else "❌"
            user_display = f"@{username}" if username else "ID без username"
            text += f"{status_emoji} {number} | 👤 {user_display}\nВремя: {created}\n\n"

    await message.answer(text)


if __name__ == "__main__":
    executor.start_polling(dp)
