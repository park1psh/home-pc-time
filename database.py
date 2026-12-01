"""SQLite 데이터베이스 연결과 테이블 초기화."""
import sqlite3
from pathlib import Path
from contextlib import contextmanager

DATABASE_PATH = Path(__file__).parent / "data" / "home_pc_time.db"


@contextmanager
def connect(database_path: str | Path = DATABASE_PATH):
    """데이터베이스에 연결하고 행을 이름으로도 읽을 수 있게 합니다."""
    path = Path(database_path) if database_path is not None else DATABASE_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize_database(database_path: str | Path = DATABASE_PATH) -> None:
    """회원, 충전, 이용 기록 테이블을 준비합니다."""
    with connect(database_path) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS members (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT NOT NULL UNIQUE,
                role TEXT NOT NULL CHECK (role IN ('admin', 'user')),
                password_hash TEXT,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS topups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                member_id INTEGER NOT NULL REFERENCES members(id),
                amount_won INTEGER NOT NULL CHECK (amount_won > 0),
                seconds INTEGER NOT NULL CHECK (seconds > 0),
                note TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
            );
            CREATE TABLE IF NOT EXISTS usage_sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                member_id INTEGER NOT NULL REFERENCES members(id),
                started_at TEXT NOT NULL,
                ended_at TEXT,
                seconds_used INTEGER NOT NULL DEFAULT 0 CHECK (seconds_used >= 0)
            );
        """)
        # 기존 첫 버전 DB에도 로그인에 필요한 열을 추가합니다.
        member_columns = {row["name"] for row in db.execute("PRAGMA table_info(members)")}
        if "password_hash" not in member_columns:
            db.execute("ALTER TABLE members ADD COLUMN password_hash TEXT")

