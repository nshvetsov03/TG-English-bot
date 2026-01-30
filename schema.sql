-- Пользователи
CREATE TABLE IF NOT EXISTS users (
    user_id BIGINT PRIMARY KEY
);

-- Все слова: и общие, и пользовательские
CREATE TABLE IF NOT EXISTS words (
    word_id SERIAL PRIMARY KEY,
    english_word VARCHAR(100) NOT NULL,
    russian_word VARCHAR(100) NOT NULL,
    is_common BOOLEAN DEFAULT FALSE  -- необязательно, но полезно
);

-- Какие слова изучает пользователь
CREATE TABLE IF NOT EXISTS user_words (
    user_id BIGINT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    word_id INT NOT NULL REFERENCES words(word_id) ON DELETE CASCADE,
    PRIMARY KEY (user_id, word_id)
);