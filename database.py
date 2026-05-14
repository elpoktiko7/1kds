import aiosqlite

DB_NAME = "moderation.db"

async def init_db():
    """Инициализация базы данных и создание всех необходимых таблиц"""
    async with aiosqlite.connect(DB_NAME) as db:
        # Менеджеры бота
        await db.execute("""
            CREATE TABLE IF NOT EXISTS managers (
                user_id INTEGER PRIMARY KEY
            )
        """)
        # Сетки чатов
        await db.execute("""
            CREATE TABLE IF NOT EXISTS chat_grids (
                chat_id INTEGER,
                grid_name TEXT,
                PRIMARY KEY (chat_id, grid_name)
            )
        """)
        # Предупреждения (текущее количество)
        await db.execute("""
            CREATE TABLE IF NOT EXISTS warns (
                chat_id INTEGER,
                user_id INTEGER,
                warn_count INTEGER DEFAULT 0,
                PRIMARY KEY (chat_id, user_id)
            )
        """)
        # Единая история наказаний (бан, мут, варн) с причинами
        await db.execute("""
            CREATE TABLE IF NOT EXISTS punishment_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER,
                user_id INTEGER,
                type TEXT, 
                reason TEXT,
                duration TEXT, 
                timestamp INTEGER
            )
        """)
        # Триггеры на слова
        await db.execute("""
            CREATE TABLE IF NOT EXISTS triggers (
                chat_id INTEGER,
                keyword TEXT,
                response TEXT,
                PRIMARY KEY (chat_id, keyword)
            )
        """)
        # Кэш пользователей для связи username -> user_id
        await db.execute("""
            CREATE TABLE IF NOT EXISTS users (
                username TEXT PRIMARY KEY,
                user_id INTEGER
            )
        """)
        await db.commit()

# --- ЛОГИКА МЕНЕДЖЕРОВ ---
async def add_manager(user_id: int):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("INSERT OR IGNORE INTO managers (user_id) VALUES (?)", (user_id,))
        await db.commit()

async def is_manager(user_id: int) -> bool:
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute("SELECT 1 FROM managers WHERE user_id = ?", (user_id,)) as cursor:
            res = await cursor.fetchone()
            return res is not None

async def get_all_managers() -> list:
    """Возвращает список всех ID менеджеров из базы данных"""
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute("SELECT user_id FROM managers") as cursor:
            rows = await cursor.fetchall()
            return [row[0] for row in rows]

# --- ЛОГИКА КЭША ПОЛЬЗОВАТЕЛЕЙ ---
async def save_user(username: str, user_id: int):
    if not username:
        return
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("""
            INSERT INTO users (username, user_id) 
            VALUES (?, ?) 
            ON CONFLICT(username) DO UPDATE SET user_id = ?
        """, (username.lower().replace("@", ""), user_id, user_id))
        await db.commit()

async def get_user_id_by_username(username: str) -> int | None:
    async with aiosqlite.connect(DB_NAME) as db:
        clean_username = username.lower().replace("@", "").strip()
        async with db.execute("SELECT user_id FROM users WHERE username = ?", (clean_username,)) as cursor:
            row = await cursor.fetchone()
            return row[0] if row else None

# --- ЛОГИКА НАКАЗАНИЙ И ЛОГОВ ---
async def log_punishment(chat_id: int, user_id: int, p_type: str, reason: str, duration: str, timestamp: int):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("""
            INSERT INTO punishment_logs (chat_id, user_id, type, reason, duration, timestamp)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (chat_id, user_id, p_type, reason, duration, timestamp))
        await db.commit()

async def add_warn(chat_id: int, user_id: int, reason: str, duration: str, timestamp: int) -> int:
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("""
            INSERT INTO warns (chat_id, user_id, warn_count) 
            VALUES (?, ?, 1)
            ON CONFLICT(chat_id, user_id) 
            DO UPDATE SET warn_count = warn_count + 1
        """, (chat_id, user_id))
        await db.commit()
        await log_punishment(chat_id, user_id, "warn", reason, duration, timestamp)
        
        async with db.execute("SELECT warn_count FROM warns WHERE chat_id = ? AND user_id = ?", (chat_id, user_id)) as cursor:
            row = await cursor.fetchone()
            return row[0] if row else 0

async def remove_warn(chat_id: int, user_id: int) -> int:
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute("SELECT warn_count FROM warns WHERE chat_id = ? AND user_id = ?", (chat_id, user_id)) as cursor:
            row = await cursor.fetchone()
            if not row or row[0] <= 0:
                return 0
            
            new_count = row[0] - 1
            if new_count == 0:
                await db.execute("DELETE FROM warns WHERE chat_id = ? AND user_id = ?", (chat_id, user_id))
            else:
                await db.execute("UPDATE warns SET warn_count = ? WHERE chat_id = ? AND user_id = ?", (new_count, chat_id, user_id))
            await db.commit()
            return new_count

async def reset_warns(chat_id: int, user_id: int):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("DELETE FROM warns WHERE chat_id = ? AND user_id = ?", (chat_id, user_id))
        await db.commit()

async def get_chat_history(chat_id: int, user_id: int) -> list:
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute("""
            SELECT type, reason, duration, timestamp FROM punishment_logs 
            WHERE chat_id = ? AND user_id = ? ORDER BY id DESC
        """, (chat_id, user_id)) as cursor:
            return await cursor.fetchall()

async def get_grid_history(grid_chats: list, user_id: int) -> list:
    if not grid_chats:
        return []
    placeholders = ",".join("?" for _ in grid_chats)
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute(f"""
            SELECT type, reason, duration, timestamp, chat_id FROM punishment_logs 
            WHERE chat_id IN ({placeholders}) AND user_id = ? ORDER BY id DESC
        """, (*grid_chats, user_id)) as cursor:
            return await cursor.fetchall()

# --- ЛОГИКА СЕТОК ЧАТОВ ---
async def add_to_grid(chat_id: int, grid_name: str):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("INSERT OR IGNORE INTO chat_grids (chat_id, grid_name) VALUES (?, ?)", (chat_id, grid_name))
        await db.commit()

async def get_chat_grids(chat_id: int) -> list:
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute("SELECT grid_name FROM chat_grids WHERE chat_id = ?", (chat_id,)) as cursor:
            rows = await cursor.fetchall()
            return [row[0] for row in rows]

async def get_chats_in_grid(grid_name: str) -> list:
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute("SELECT chat_id FROM chat_grids WHERE grid_name = ?", (grid_name,)) as cursor:
            rows = await cursor.fetchall()
            return [row[0] for row in rows]

# --- ЛОГИКА ТРИГГЕРОВ ---
async def set_trigger(chat_id: int, keyword: str, response: str):
    async with aiosqlite.connect(DB_NAME) as db:
        await db.execute("""
            INSERT INTO triggers (chat_id, keyword, response) 
            VALUES (?, ?, ?)
            ON CONFLICT(chat_id, keyword) 
            DO UPDATE SET response = ?
        """, (chat_id, keyword, response, response))
        await db.commit()

async def get_triggers(chat_id: int) -> dict:
    async with aiosqlite.connect(DB_NAME) as db:
        async with db.execute("SELECT keyword, response FROM triggers WHERE chat_id = ?", (chat_id,)) as cursor:
            rows = await cursor.fetchall()
            return {row[0]: row[1] for row in rows}
