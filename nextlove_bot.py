#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
💘 NextLoveBot - Telegram Dating Bot
Полностью готовый бот-знакомств в стиле Tinder
Python 3.8+ | aiogram 3.x | SQLite
"""

import asyncio
import logging
import sqlite3
from datetime import datetime
from typing import Optional, Dict, Any

from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import (
    Message,
    CallbackQuery,
    InlineKeyboardMarkup,
    InlineKeyboardButton,
    ReplyKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardRemove,
)

# ==================== КОНФИГУРАЦИЯ ====================
BOT_TOKEN = "8724111498:AAFA8l4X87Idyavkas_N2CR3GbqV30ftmBM"  # 👈 ВСТАВЬ ТОКЕН ОТ @BotFather
DB_NAME = "nextlove.db"

# ==================== ЛОГИРОВАНИЕ ====================
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[logging.StreamHandler()]
)
logger = logging.getLogger(__name__)

# ==================== БАЗА ДАННЫХ ====================
def init_db():
    """Создание таблиц БД при первом запуске"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    # Таблица пользователей
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            first_name TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            last_active TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # Таблица профилей/анкет
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS profiles (
            user_id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            age INTEGER NOT NULL,
            gender TEXT NOT NULL,
            looking_for TEXT NOT NULL,
            city TEXT,
            about TEXT,
            photo_file_id TEXT,
            is_active INTEGER DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(user_id)
        )
    """)

    # Таблица лайков
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS likes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            from_user_id INTEGER NOT NULL,
            to_user_id INTEGER NOT NULL,
            value INTEGER NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(from_user_id, to_user_id),
            FOREIGN KEY (from_user_id) REFERENCES users(user_id),
            FOREIGN KEY (to_user_id) REFERENCES users(user_id)
        )
    """)

    # Таблица матчей
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS matches (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user1_id INTEGER NOT NULL,
            user2_id INTEGER NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            is_active INTEGER DEFAULT 1,
            FOREIGN KEY (user1_id) REFERENCES users(user_id),
            FOREIGN KEY (user2_id) REFERENCES users(user_id)
        )
    """)

    conn.commit()
    conn.close()
    logger.info("✅ База данных инициализирована")

# ==================== FSM СОСТОЯНИЯ ====================
class ProfileForm(StatesGroup):
    """Состояния для заполнения анкеты"""
    name = State()
    age = State()
    gender = State()
    looking_for = State()
    city = State()
    about = State()
    photo = State()

# ==================== ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ БД ====================
def get_user(user_id: int) -> Optional[Dict]:
    """Получить данные пользователя"""
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM users WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None

def create_user(user_id: int, username: str, first_name: str):
    """Создать нового пользователя"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute(
        "INSERT OR IGNORE INTO users (user_id, username, first_name) VALUES (?, ?, ?)",
        (user_id, username, first_name)
    )
    conn.commit()
    conn.close()

def get_profile(user_id: int) -> Optional[Dict]:
    """Получить профиль пользователя"""
    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    cursor.execute("SELECT * FROM profiles WHERE user_id = ?", (user_id,))
    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None

def save_profile(user_id: int, data: Dict):
    """Сохранить профиль"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT OR REPLACE INTO profiles 
        (user_id, name, age, gender, looking_for, city, about, photo_file_id, is_active)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)
    """, (
        user_id,
        data['name'],
        data['age'],
        data['gender'],
        data['looking_for'],
        data.get('city', 'Не указан'),
        data.get('about', ''),
        data.get('photo_file_id', '')
    ))
    conn.commit()
    conn.close()

def get_next_profile(user_id: int) -> Optional[Dict]:
    """Получить следующую анкету для просмотра"""
    my_profile = get_profile(user_id)
    if not my_profile:
        return None

    conn = sqlite3.connect(DB_NAME)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    # Ищем профили по фильтрам и исключаем уже оцененные
    cursor.execute("""
        SELECT p.* FROM profiles p
        WHERE p.user_id != ?
        AND p.is_active = 1
        AND p.gender = ?
        AND p.user_id NOT IN (
            SELECT to_user_id FROM likes WHERE from_user_id = ?
        )
        ORDER BY RANDOM()
        LIMIT 1
    """, (user_id, my_profile['looking_for'], user_id))

    row = cursor.fetchone()
    conn.close()
    return dict(row) if row else None

def save_like(from_user_id: int, to_user_id: int, value: int):
    """Сохранить лайк/дизлайк"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT OR REPLACE INTO likes (from_user_id, to_user_id, value)
        VALUES (?, ?, ?)
    """, (from_user_id, to_user_id, value))
    conn.commit()
    conn.close()

def check_match(user1_id: int, user2_id: int) -> bool:
    """Проверить взаимный лайк"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("""
        SELECT COUNT(*) FROM likes
        WHERE from_user_id = ? AND to_user_id = ? AND value = 1
    """, (user2_id, user1_id))
    result = cursor.fetchone()[0]
    conn.close()
    return result > 0

def create_match(user1_id: int, user2_id: int):
    """Создать матч"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO matches (user1_id, user2_id)
        VALUES (?, ?)
    """, (user1_id, user2_id))
    conn.commit()
    conn.close()

def get_stats(user_id: int) -> Dict:
    """Получить статистику пользователя"""
    conn = sqlite3.connect(DB_NAME)
    cursor = conn.cursor()

    # Получено лайков
    cursor.execute("""
        SELECT COUNT(*) FROM likes
        WHERE to_user_id = ? AND value = 1
    """, (user_id,))
    received_likes = cursor.fetchone()[0]

    # Отправлено лайков
    cursor.execute("""
        SELECT COUNT(*) FROM likes
        WHERE from_user_id = ? AND value = 1
    """, (user_id,))
    sent_likes = cursor.fetchone()[0]

    # Матчи
    cursor.execute("""
        SELECT COUNT(*) FROM matches
        WHERE (user1_id = ? OR user2_id = ?) AND is_active = 1
    """, (user_id, user_id))
    matches = cursor.fetchone()[0]

    conn.close()

    return {
        'received_likes': received_likes,
        'sent_likes': sent_likes,
        'matches': matches
    }

# ==================== КЛАВИАТУРЫ ====================
def main_menu_kb() -> ReplyKeyboardMarkup:
    """Главное меню"""
    kb = [
        [KeyboardButton(text="❤️ Искать пару")],
        [KeyboardButton(text="👤 Мой профиль"), KeyboardButton(text="📊 Статистика")],
        [KeyboardButton(text="⚙️ Редактировать профиль"), KeyboardButton(text="❓ Помощь")]
    ]
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True)

def gender_kb() -> ReplyKeyboardMarkup:
    """Клавиатура выбора пола"""
    kb = [
        [KeyboardButton(text="👨 Мужской"), KeyboardButton(text="👩 Женский")]
    ]
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True, one_time_keyboard=True)

def looking_for_kb() -> ReplyKeyboardMarkup:
    """Клавиатура 'Кого ищу'"""
    kb = [
        [KeyboardButton(text="👨 Парней"), KeyboardButton(text="👩 Девушек")],
        [KeyboardButton(text="💑 Всех")]
    ]
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True, one_time_keyboard=True)

def like_dislike_kb(profile_user_id: int) -> InlineKeyboardMarkup:
    """Кнопки лайк/дизлайк под анкетой"""
    kb = [
        [
            InlineKeyboardButton(text="💔 Пропустить", callback_data=f"dislike:{profile_user_id}"),
            InlineKeyboardButton(text="❤️ Нравится", callback_data=f"like:{profile_user_id}")
        ]
    ]
    return InlineKeyboardMarkup(inline_keyboard=kb)

def skip_photo_kb() -> ReplyKeyboardMarkup:
    """Кнопка пропуска фото"""
    kb = [[KeyboardButton(text="⏭ Пропустить фото")]]
    return ReplyKeyboardMarkup(keyboard=kb, resize_keyboard=True, one_time_keyboard=True)

# ==================== ФОРМАТИРОВАНИЕ АНКЕТЫ ====================
def format_profile(profile: Dict) -> str:
    """Красивый вывод анкеты"""
    gender_emoji = "👨" if profile['gender'] == "Мужской" else "👩"

    text = f"{gender_emoji} <b>{profile['name']}, {profile['age']}</b>\n"
    text += f"📍 {profile['city']}\n\n"

    if profile['about']:
        text += f"💬 <i>{profile['about']}</i>\n\n"

    return text

# ==================== ХЕНДЛЕРЫ ====================
router = Router()

@router.message(CommandStart())
async def cmd_start(message: Message):
    """Команда /start"""
    user_id = message.from_user.id
    username = message.from_user.username or ""
    first_name = message.from_user.first_name or "Пользователь"

    # Создаём пользователя если новый
    create_user(user_id, username, first_name)

    profile = get_profile(user_id)

    if profile:
        await message.answer(
            f"С возвращением, <b>{profile['name']}</b>! 💘\n\n"
            "Используй меню ниже:",
            reply_markup=main_menu_kb()
        )
    else:
        await message.answer(
            "💘 <b>Добро пожаловать в NextLoveBot!</b>\n\n"
            "Это бот для знакомств в стиле Tinder 🔥\n\n"
            "Чтобы начать, заполни свою анкету:\n"
            "👉 /profile",
            reply_markup=ReplyKeyboardRemove()
        )

@router.message(Command("profile"))
async def cmd_create_profile(message: Message, state: FSMContext):
    """Начать заполнение анкеты"""
    await state.set_state(ProfileForm.name)
    await message.answer(
        "📝 <b>Создание анкеты</b>\n\n"
        "Как тебя зовут?",
        reply_markup=ReplyKeyboardRemove()
    )

@router.message(ProfileForm.name)
async def process_name(message: Message, state: FSMContext):
    """Обработка имени"""
    await state.update_data(name=message.text)
    await state.set_state(ProfileForm.age)
    await message.answer("Сколько тебе лет? (введи число)")

@router.message(ProfileForm.age)
async def process_age(message: Message, state: FSMContext):
    """Обработка возраста"""
    if not message.text.isdigit():
        await message.answer("❌ Введи число!")
        return

    age = int(message.text)
    if age < 18 or age > 100:
        await message.answer("❌ Возраст должен быть от 18 до 100 лет")
        return

    await state.update_data(age=age)
    await state.set_state(ProfileForm.gender)
    await message.answer(
        "Твой пол?",
        reply_markup=gender_kb()
    )

@router.message(ProfileForm.gender)
async def process_gender(message: Message, state: FSMContext):
    """Обработка пола"""
    if message.text not in ["👨 Мужской", "👩 Женский"]:
        await message.answer("❌ Выбери из кнопок!")
        return

    gender = message.text.replace("👨 ", "").replace("👩 ", "")
    await state.update_data(gender=gender)
    await state.set_state(ProfileForm.looking_for)
    await message.answer(
        "Кого ищешь?",
        reply_markup=looking_for_kb()
    )

@router.message(ProfileForm.looking_for)
async def process_looking_for(message: Message, state: FSMContext):
    """Обработка 'кого ищу'"""
    looking_map = {
        "👨 Парней": "Мужской",
        "👩 Девушек": "Женский",
        "💑 Всех": "Все"
    }

    if message.text not in looking_map:
        await message.answer("❌ Выбери из кнопок!")
        return

    await state.update_data(looking_for=looking_map[message.text])
    await state.set_state(ProfileForm.city)
    await message.answer(
        "Из какого ты города?",
        reply_markup=ReplyKeyboardRemove()
    )

@router.message(ProfileForm.city)
async def process_city(message: Message, state: FSMContext):
    """Обработка города"""
    await state.update_data(city=message.text)
    await state.set_state(ProfileForm.about)
    await message.answer("Расскажи немного о себе (макс. 200 символов):")

@router.message(ProfileForm.about)
async def process_about(message: Message, state: FSMContext):
    """Обработка описания"""
    about = message.text[:200]
    await state.update_data(about=about)
    await state.set_state(ProfileForm.photo)
    await message.answer(
        "Отправь своё фото 📸\n\n"
        "Или нажми «Пропустить фото»",
        reply_markup=skip_photo_kb()
    )

@router.message(ProfileForm.photo, F.photo)
async def process_photo(message: Message, state: FSMContext):
    """Обработка фото"""
    photo_file_id = message.photo[-1].file_id
    await state.update_data(photo_file_id=photo_file_id)
    await finalize_profile(message, state)

@router.message(ProfileForm.photo, F.text == "⏭ Пропустить фото")
async def skip_photo(message: Message, state: FSMContext):
    """Пропуск фото"""
    await finalize_profile(message, state)

async def finalize_profile(message: Message, state: FSMContext):
    """Завершение создания профиля"""
    data = await state.get_data()
    user_id = message.from_user.id

    save_profile(user_id, data)
    await state.clear()

    await message.answer(
        "✅ <b>Анкета успешно создана!</b>\n\n"
        "Теперь можешь искать пару 💘",
        reply_markup=main_menu_kb()
    )

@router.message(F.text == "❤️ Искать пару")
async def browse_profiles(message: Message):
    """Начать просмотр анкет"""
    user_id = message.from_user.id

    my_profile = get_profile(user_id)
    if not my_profile:
        await message.answer(
            "❌ Сначала создай свою анкету:\n"
            "👉 /profile"
        )
        return

    next_profile = get_next_profile(user_id)

    if not next_profile:
        await message.answer(
            "😔 <b>Анкеты закончились!</b>\n\n"
            "Попробуй позже или измени фильтры поиска"
        )
        return

    await show_profile(message, next_profile)

async def show_profile(message: Message, profile: Dict):
    """Показать анкету с кнопками"""
    text = format_profile(profile)
    kb = like_dislike_kb(profile['user_id'])

    if profile['photo_file_id']:
        await message.answer_photo(
            photo=profile['photo_file_id'],
            caption=text,
            reply_markup=kb
        )
    else:
        await message.answer(
            text,
            reply_markup=kb
        )

@router.callback_query(F.data.startswith("like:"))
async def process_like(callback: CallbackQuery):
    """Обработка лайка"""
    await callback.answer()

    from_user_id = callback.from_user.id
    to_user_id = int(callback.data.split(":")[1])

    save_like(from_user_id, to_user_id, 1)

    # Проверяем взаимный лайк
    if check_match(from_user_id, to_user_id):
        create_match(from_user_id, to_user_id)

        # Уведомляем обоих
        to_profile = get_profile(to_user_id)
        from_profile = get_profile(from_user_id)

        await callback.message.answer(
            f"💘 <b>У тебя новый матч!</b>\n\n"
            f"Вы понравились друг другу с {to_profile['name']}\n"
            f"👉 @{callback.bot.get_me().username} (ID: {to_user_id})"
        )

        try:
            await callback.bot.send_message(
                to_user_id,
                f"💘 <b>У тебя новый матч!</b>\n\n"
                f"Вы понравились друг другу с {from_profile['name']}\n"
                f"👉 @{callback.from_user.username or 'пользователь'} (ID: {from_user_id})"
            )
        except:
            pass
    else:
        await callback.message.answer("❤️ Лайк отправлен!")

    # Показываем следующую анкету
    next_profile = get_next_profile(from_user_id)
    if next_profile:
        await show_profile(callback.message, next_profile)
    else:
        await callback.message.answer(
            "😔 Анкеты закончились!\n"
            "Возвращайся позже 💘",
            reply_markup=main_menu_kb()
        )

@router.callback_query(F.data.startswith("dislike:"))
async def process_dislike(callback: CallbackQuery):
    """Обработка дизлайка"""
    await callback.answer("💔 Пропущено")

    from_user_id = callback.from_user.id
    to_user_id = int(callback.data.split(":")[1])

    save_like(from_user_id, to_user_id, 0)

    # Показываем следующую анкету
    next_profile = get_next_profile(from_user_id)
    if next_profile:
        await show_profile(callback.message, next_profile)
    else:
        await callback.message.answer(
            "😔 Анкеты закончились!\n"
            "Возвращайся позже 💘",
            reply_markup=main_menu_kb()
        )

@router.message(F.text == "👤 Мой профиль")
async def show_my_profile(message: Message):
    """Показать свою анкету"""
    user_id = message.from_user.id
    profile = get_profile(user_id)

    if not profile:
        await message.answer(
            "❌ У тебя ещё нет анкеты.\n"
            "Создай её: /profile"
        )
        return

    text = format_profile(profile)

    if profile['photo_file_id']:
        await message.answer_photo(
            photo=profile['photo_file_id'],
            caption=text
        )
    else:
        await message.answer(text)

@router.message(F.text == "📊 Статистика")
async def show_stats(message: Message):
    """Показать статистику"""
    user_id = message.from_user.id
    profile = get_profile(user_id)

    if not profile:
        await message.answer(
            "❌ Сначала создай анкету: /profile"
        )
        return

    stats = get_stats(user_id)

    text = (
        f"📊 <b>Твоя статистика</b>\n\n"
        f"❤️ Отправлено лайков: {stats['sent_likes']}\n"
        f"💘 Получено лайков: {stats['received_likes']}\n"
        f"🔥 Матчей: {stats['matches']}"
    )

    await message.answer(text)

@router.message(F.text == "⚙️ Редактировать профиль")
async def edit_profile_start(message: Message, state: FSMContext):
    """Начать редактирование профиля"""
    user_id = message.from_user.id
    profile = get_profile(user_id)

    if not profile:
        await message.answer(
            "❌ Сначала создай анкету: /profile"
        )
        return

    await message.answer(
        "⚙️ Чтобы изменить анкету, заполни её заново:\n"
        "👉 /profile"
    )

@router.message(F.text == "❓ Помощь")
@router.message(Command("help"))
async def cmd_help(message: Message):
    """Помощь"""
    text = (
        "❓ <b>Справка NextLoveBot</b>\n\n"
        "📝 /profile — создать/изменить анкету\n"
        "❤️ Искать пару — смотреть анкеты\n"
        "👤 Мой профиль — твоя анкета\n"
        "📊 Статистика — лайки и матчи\n\n"
        "💘 Как работает:\n"
        "1. Заполни анкету\n"
        "2. Смотри анкеты других\n"
        "3. Ставь лайки ❤️\n"
        "4. При взаимном лайке — получаешь контакт!\n\n"
        "🔥 Удачи в поиске!"
    )
    await message.answer(text)

# ==================== MAIN ====================
async def main():
    """Запуск бота"""
    init_db()

    bot = Bot(token=BOT_TOKEN, parse_mode="HTML")
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)

    logger.info("💘 NextLoveBot запущен!")
    await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())

if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        logger.info("🛑 Бот остановлен")
