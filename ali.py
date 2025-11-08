import asyncio
import sqlite3
from datetime import datetime, timedelta
from aiogram import Bot, Dispatcher, types, F
from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command

# --- BOT TOKEN ---
TOKEN = "8231754074:AAFyyJoLWoxbuP6BiUi5ZkMy036ddAnFXwk"
bot = Bot(token=TOKEN)
dp = Dispatcher()

# --- DATABASE ---
conn = sqlite3.connect("database.db")
cursor = conn.cursor()

cursor.execute("""CREATE TABLE IF NOT EXISTS users (
    user_id INTEGER PRIMARY KEY,
    username TEXT,
    created_at TEXT
)""")
cursor.execute("""CREATE TABLE IF NOT EXISTS groups (
    group_id INTEGER PRIMARY KEY AUTOINCREMENT,
    link TEXT
)""")
cursor.execute("""CREATE TABLE IF NOT EXISTS admins (
    admin_id INTEGER PRIMARY KEY
)""")
cursor.execute("""CREATE TABLE IF NOT EXISTS ads (
    ad_id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER,
    group_link TEXT,
    text TEXT,
    days INTEGER,
    price INTEGER,
    status TEXT,
    check_photo TEXT,
    start_time TEXT,
    end_time TEXT
)""")
cursor.execute("""CREATE TABLE IF NOT EXISTS settings (
    id INTEGER PRIMARY KEY,
    price INTEGER
)""")
conn.commit()

# --- ADMIN IDS ---
cursor.execute("SELECT admin_id FROM admins")
admins_in_db = cursor.fetchall()
ADMIN_IDS = [int(a[0]) for a in admins_in_db] + [7614962801]

# --- ADVERTISE DATA ---
advertise_data = {}

# --- START / HELP ---
@dp.message(Command("start"))
async def start(message: types.Message):
    cursor.execute("SELECT link FROM groups")
    groups = cursor.fetchall()
    if not groups:
        await message.answer("Hozircha reklama qilish uchun guruhlar yo‘q.")
    else:
        text = "Reklama berish mumkin bo‘lgan guruhlar:\n" + "\n".join([g[0] for g in groups])
        await message.answer(text)

@dp.message(Command("help"))
async def help_user(message: types.Message):
    await message.answer("/start — guruhlarni ko‘rsatadi\n/advertise — reklama berish\n/admin — admin panel")

# --- ADVERTISE ---
@dp.message(Command("advertise"))
async def advertise(message: types.Message):
    user_id = message.from_user.id
    username = message.from_user.username or "NoUsername"
    cursor.execute(
        "INSERT OR IGNORE INTO users (user_id, username, created_at) VALUES (?, ?, ?)",
        (user_id, username, datetime.now().isoformat())
    )
    conn.commit()

    advertise_data[user_id] = {}
    await message.answer("Reklama matnini yuboring:")

@dp.message()
async def handle_advertise_text(message: types.Message):
    if not message.text and not message.photo and not message.document:
        return

    user_id = message.from_user.id
    if user_id not in advertise_data:
        return

    data = advertise_data[user_id]

    # --- TEXT ---
    if 'text' not in data and message.text:
        data['text'] = message.text
        cursor.execute("SELECT link FROM groups")
        groups = cursor.fetchall()
        if not groups:
            await message.answer("Hozircha reklama qilish uchun guruhlar yo‘q.")
            return

        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text=g[0], callback_data=f"group:{g[0]}")] for g in groups
        ])
        await message.answer("Qaysi guruhda reklama qilmoqchisiz?", reply_markup=keyboard)
        return

    # --- DAYS ---
    if 'group' in data and 'days' not in data and message.text:
        try:
            days = int(message.text)
            data['days'] = days
        except ValueError:
            await message.answer("Faqat raqam kiriting.")
            return

        cursor.execute("SELECT price FROM settings WHERE id=1")
        result = cursor.fetchone()
        price_per_day = result[0] if result else 5000
        total_price = price_per_day * data['days']
        data['price'] = total_price

        await message.answer(
            f"Sizning reklamangiz {data['days']} kun davomida pin qilinadi, to‘lov {total_price} so‘m.\n"
            f"Pulni quyidagi karta orqali o‘tkazing: 1234 5678 9012 3456\n"
            f"To‘lov qilganingizdan so‘ng 'Pul o‘tkazildi' deb xabar bering."
        )
        return

    # --- PAYMENT CONFIRM ---
    if message.text and message.text.lower() == "pul o‘tkazildi":
        await message.answer("Iltimos, to‘lov chekini yoki screenshotni yuboring:")
        return

    # --- CHECK PHOTO / DOCUMENT ---
    if message.photo or message.document:
        file_id = message.photo[-1].file_id if message.photo else message.document.file_id
        cursor.execute("""INSERT INTO ads (user_id, group_link, text, days, price, status, check_photo, start_time, end_time)
                          VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                       (user_id, data['group'], data['text'], data['days'], data['price'], "pending", file_id, None, None))
        conn.commit()

        for admin_id in ADMIN_IDS:
            keyboard = InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="✅ Tasdiqlash", callback_data=f"approve:{user_id}"),
                InlineKeyboardButton(text="❌ Rad etish", callback_data=f"reject:{user_id}")
            ]])
            await bot.send_photo(admin_id, file_id, caption=f"Foydalanuvchi {user_id} reklama berishni xohlaydi.", reply_markup=keyboard)

        await message.answer("Chek adminga yuborildi. Tasdiqlashni kuting.")
        advertise_data.pop(user_id)

# --- SELECT GROUP ---
@dp.callback_query(F.data.startswith("group:"))
async def select_group(callback: types.CallbackQuery):
    user_id = callback.from_user.id
    group_link = callback.data.split(":")[1]
    advertise_data[user_id]['group'] = group_link
    await callback.message.answer("Reklama davomiyligini kunlarda kiriting (masalan: 1, 2, 3):")

# --- ADMIN APPROVE / REJECT ---
@dp.callback_query(F.data.startswith("approve:"))
async def approve_ad(callback: types.CallbackQuery):
    user_id = int(callback.data.split(":")[1])
    cursor.execute("SELECT ad_id, group_link, text, days FROM ads WHERE user_id=? AND status='pending'", (user_id,))
    ad = cursor.fetchone()
    if not ad:
        await callback.message.answer("Reklama topilmadi.")
        return
    ad_id, group_link, text, days = ad

    try:
        sent = await bot.send_message(group_link, text)
        await bot.pin_chat_message(group_link, sent.message_id)
    except Exception as e:
        await callback.message.answer(f"Guruhga reklama yuborilmadi: {e}")
        return

    start_time = datetime.now().isoformat()
    end_time = (datetime.now() + timedelta(days=days)).isoformat()
    cursor.execute("UPDATE ads SET status='approved', start_time=?, end_time=? WHERE ad_id=?",
                   (start_time, end_time, ad_id))
    conn.commit()
    await callback.message.answer("Reklama tasdiqlandi va guruhga yuborildi.")

@dp.callback_query(F.data.startswith("reject:"))
async def reject_ad(callback: types.CallbackQuery):
    user_id = int(callback.data.split(":")[1])
    cursor.execute("UPDATE ads SET status='rejected' WHERE user_id=? AND status='pending'", (user_id,))
    conn.commit()
    await callback.message.answer("Reklama rad etildi.")
    await bot.send_message(user_id, "Sizning reklamangiz rad etildi. Pul qaytarilishi yoki boshqa ko‘rsatmalarni admin bilan kelishib oling.")

# --- ADMIN PANEL ---
@dp.message(Command("admin"))
async def admin_panel(message: types.Message):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("Siz admin emassiz.")
        return
    text = (
        "Admin panel:\n"
        "/addgroup <link> — yangi guruh qo‘shish\n"
        "/delgroup <link> — guruhni o‘chirish\n"
        "/addadmin <user_id> — yangi admin qo‘shish\n"
        "/deladmin <user_id> — adminni o‘chirish\n"
        "/setprice <summa> — kunlik narx belgilash\n"
        "/users — foydalanuvchilar ro‘yxati"
    )
    await message.answer(text)

# --- ADD / DEL GROUP ---
@dp.message(Command("addgroup"))
async def add_group(message: types.Message):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("Siz admin emassiz.")
        return
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        await message.answer("Guruh linkini kiriting: /addgroup <link>")
        return
    link = args[1]
    cursor.execute("INSERT INTO groups (link) VALUES (?)", (link,))
    conn.commit()
    await message.answer(f"Guruh qo‘shildi: {link}")

@dp.message(Command("delgroup"))
async def del_group(message: types.Message):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("Siz admin emassiz.")
        return
    args = message.text.split(maxsplit=1)
    if len(args) < 2:
        await message.answer("Guruh linkini kiriting: /delgroup <link>")
        return
    link = args[1]
    cursor.execute("DELETE FROM groups WHERE link=?", (link,))
    conn.commit()
    await message.answer(f"Guruh o‘chirildi: {link}")

# --- ADD / DEL ADMIN ---
@dp.message(Command("addadmin"))
async def add_admin(message: types.Message):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("Siz admin emassiz.")
        return
    args = message.text.split(maxsplit=1)
    if len(args) < 2 or not args[1].isdigit():
        await message.answer("Iltimos, user_id kiriting: /addadmin <user_id>")
        return
    new_admin = int(args[1])
    cursor.execute("INSERT OR IGNORE INTO admins (admin_id) VALUES (?)", (new_admin,))
    if new_admin not in ADMIN_IDS:
        ADMIN_IDS.append(new_admin)
    conn.commit()
    await message.answer(f"Yangi admin qo‘shildi: {new_admin}")

@dp.message(Command("deladmin"))
async def del_admin(message: types.Message):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("Siz admin emassiz.")
        return
    args = message.text.split(maxsplit=1)
    if len(args) < 2 or not args[1].isdigit():
        await message.answer("Iltimos, user_id kiriting: /deladmin <user_id>")
        return
    remove_admin = int(args[1])
    cursor.execute("DELETE FROM admins WHERE admin_id=?", (remove_admin,))
    if remove_admin in ADMIN_IDS:
        ADMIN_IDS.remove(remove_admin)
    conn.commit()
    await message.answer(f"Admin o‘chirildi: {remove_admin}")

# --- SET PRICE ---
@dp.message(Command("setprice"))
async def set_price(message: types.Message):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("Siz admin emassiz.")
        return
    args = message.text.split(maxsplit=1)
    if len(args) < 2 or not args[1].isdigit():
        await message.answer("Iltimos, raqam kiriting: /setprice <summa>")
        return
    price = int(args[1])
    cursor.execute("INSERT OR REPLACE INTO settings (id, price) VALUES (1, ?)", (price,))
    conn.commit()
    await message.answer(f"Kunlik narx belgilandi: {price} so‘m")

# --- USERS LIST ---
@dp.message(Command("users"))
async def list_users(message: types.Message):
    if message.from_user.id not in ADMIN_IDS:
        await message.answer("Siz admin emassiz.")
        return
    cursor.execute("SELECT user_id, username, created_at FROM users")
    users = cursor.fetchall()
    if not users:
        await message.answer("Foydalanuvchilar topilmadi.")
        return
    text = "Foydalanuvchilar:\n" + "\n".join([f"{u[1]} ({u[0]}) — {u[2]}" for u in users])
    await message.answer(text)

# --- AUTO UNPIN ---
async def check_ads():
    while True:
        now = datetime.now()
        cursor.execute("SELECT ad_id, group_link, end_time FROM ads WHERE status='approved'")
        ads = cursor.fetchall()
        for ad_id, group_link, end_time in ads:
            if end_time and datetime.fromisoformat(end_time) <= now:
                try:
                    await bot.unpin_all_chat_messages(group_link)
                except:
                    pass
                cursor.execute("UPDATE ads SET status='finished' WHERE ad_id=?", (ad_id,))
                conn.commit()
                cursor.execute("SELECT user_id FROM ads WHERE ad_id=?", (ad_id,))
                user_id = cursor.fetchone()[0]
                await bot.send_message(user_id, "Sizning reklamangiz muddati tugadi.")
        await asyncio.sleep(3600)

# --- MAIN ---
async def main():
    asyncio.create_task(check_ads())
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
