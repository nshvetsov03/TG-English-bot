import os
from dotenv import load_dotenv
import random
import psycopg2
from telebot import TeleBot, types

# === НАСТРОЙКИ ===
load_dotenv()

TOKEN = os.getenv('TELEGRAM_TOKEN')
DB_CONFIG = {
    'host': 'localhost',
    'port': 5432,
    'database': 'english_card',
    'user': 'postgres',
    'password': os.getenv('DB_PASSWORD')
}


def get_db_connection():
    return psycopg2.connect(**DB_CONFIG)


# === РАБОТА С БД ===
def init_db():
    """Создаёт таблицы и заполняет общие слова"""
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            # Таблицы
            cur.execute("""
                CREATE TABLE IF NOT EXISTS users (
                    user_id BIGINT PRIMARY KEY
                );
                CREATE TABLE IF NOT EXISTS words (
                    word_id SERIAL PRIMARY KEY,
                    english_word VARCHAR(100) NOT NULL,
                    russian_word VARCHAR(100) NOT NULL
                );
                CREATE TABLE IF NOT EXISTS user_words (
                    user_id BIGINT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                    word_id INT NOT NULL REFERENCES words(word_id) ON DELETE CASCADE,
                    PRIMARY KEY (user_id, word_id)
                );
            """)

            # Общие слова (только если таблица пуста)
            cur.execute("SELECT COUNT(*) FROM words")
            if cur.fetchone()[0] == 0:
                common_words = [
                    ('green', 'зелёный'),
                    ('red', 'красный'),
                    ('blue', 'синий'),
                    ('yellow', 'жёлтый'),
                    ('hello', 'привет'),
                    ('goodbye', 'пока'),
                    ('cat', 'кот'),
                    ('dog', 'собака'),
                    ('book', 'книга'),
                    ('house', 'дом')
                ]
                for eng, rus in common_words:
                    cur.execute(
                        "INSERT INTO words (english_word, russian_word) VALUES (%s, %s)",
                        (eng, rus)
                    )
                print("✅ Общие слова добавлены в БД")
            conn.commit()


def ensure_user_exists(user_id):
    """Добавляет пользователя и все общие слова в его список"""
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            # Добавляем пользователя
            cur.execute("INSERT INTO users (user_id) VALUES (%s) ON CONFLICT DO NOTHING", (user_id,))

            # Добавляем все существующие слова в его список (если ещё не добавлены)
            cur.execute("""
                INSERT INTO user_words (user_id, word_id)
                SELECT %s, word_id
                FROM words
                ON CONFLICT DO NOTHING
            """, (user_id,))
            conn.commit()


def get_random_word_for_user(user_id):
    """Возвращает случайное слово из списка пользователя"""
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT w.english_word, w.russian_word
                FROM user_words uw
                JOIN words w ON uw.word_id = w.word_id
                WHERE uw.user_id = %s
                ORDER BY RANDOM()
                LIMIT 1
            """, (user_id,))
            return cur.fetchone()


def get_other_words(exclude_english, limit=3):
    """Возвращает другие английские слова (не текущее)"""
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT english_word
                FROM words
                WHERE english_word != %s
                ORDER BY RANDOM()
                LIMIT %s
            """, (exclude_english, limit))
            return [row[0] for row in cur.fetchall()]


def add_word_to_user(user_id, eng, rus):
    """Добавляет новое слово и связывает с пользователем"""
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            # Добавляем слово
            cur.execute(
                "INSERT INTO words (english_word, russian_word) VALUES (%s, %s) RETURNING word_id",
                (eng.lower(), rus)
            )
            word_id = cur.fetchone()[0]

            # Связываем с пользователем
            cur.execute(
                "INSERT INTO user_words (user_id, word_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                (user_id, word_id)
            )
            conn.commit()


def delete_word_from_user(user_id, eng):
    """Удаляет слово из списка пользователя"""
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                DELETE FROM user_words
                USING words
                WHERE user_words.user_id = %s
                  AND user_words.word_id = words.word_id
                  AND words.english_word = %s
            """, (user_id, eng.lower()))
            conn.commit()


# КОМАНДЫ
class Command:
    ADD_WORD = 'Добавить слово ➕'
    DELETE_WORD = 'Удалить слово🔙'
    NEXT = 'Дальше ⏭'


# БОТ
bot = TeleBot(TOKEN)


@bot.message_handler(commands=['start'])
def start(message):
    user_id = message.from_user.id
    ensure_user_exists(user_id)

    word = get_random_word_for_user(user_id)
    if not word:
        bot.send_message(message.chat.id, "Нет слов для изучения. Добавьте первое!")
        return

    target, translate = word
    others = get_other_words(target, limit=3)

    # Формируем кнопки
    buttons = [target] + others
    random.shuffle(buttons)
    markup = types.ReplyKeyboardMarkup(row_width=2, resize_keyboard=True)
    markup.add(*buttons)
    markup.row(Command.NEXT, Command.ADD_WORD, Command.DELETE_WORD)

    bot.send_message(
        message.chat.id,
        f"Выбери перевод:\n🇷🇺 {translate}",
        reply_markup=markup
    )
    # Сохраняем правильный ответ в состоянии (упрощённо через глобальную переменную)
    global current_target
    current_target = target


@bot.message_handler(func=lambda msg: msg.text == Command.NEXT)
def next_card(message):
    start(message)


@bot.message_handler(func=lambda msg: msg.text == Command.ADD_WORD)
def add_word_start(message):
    msg = bot.send_message(message.chat.id, "Введите слово на английском:")
    bot.register_next_step_handler(msg, process_add_eng)


def process_add_eng(message):
    eng = message.text.strip()
    msg = bot.send_message(message.chat.id, "Введите перевод на русском:")
    bot.register_next_step_handler(msg, process_add_rus, eng)


def process_add_rus(message, eng):
    rus = message.text.strip()
    add_word_to_user(message.from_user.id, eng, rus)
    bot.send_message(message.chat.id, f"Слово '{eng}' добавлено!")
    start(message)


@bot.message_handler(func=lambda msg: msg.text == Command.DELETE_WORD)
def delete_word_start(message):
    msg = bot.send_message(message.chat.id, "Введите слово на английском для удаления:")
    bot.register_next_step_handler(msg, process_delete)


def process_delete(message):
    word = message.text.strip()
    delete_word_from_user(message.from_user.id, word)
    bot.send_message(message.chat.id, f"Слово '{word}' удалено!")
    start(message)


@bot.message_handler(content_types=['text'])
def handle_answer(message):
    global current_target
    if message.text == current_target:
        bot.send_message(message.chat.id, "✅ Правильно!")
    else:
        bot.send_message(message.chat.id, "❌ Неправильно. Попробуй ещё!")
    start(message)


# ЗАПУСК
if __name__ == "__main__":
    init_db()  # Создаём таблицы и общие слова
    print("🚀 Бот запущен!")
    bot.infinity_polling(skip_pending=True)