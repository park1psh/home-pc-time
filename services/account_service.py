"""회원 등록과 잔여 시간 조회."""
from database import connect
from services.auth_service import hash_password


def add_member(username: str, role: str = "user", database_path=None, password: str | None = None) -> int:
    if not username.strip():
        raise ValueError("아이디를 입력해 주세요.")
    if role not in ("admin", "user"):
        raise ValueError("역할은 admin 또는 user여야 합니다.")
    password_hash = hash_password(password) if password else None
    with connect(database_path) as db:
        cursor = db.execute("INSERT INTO members(username, role, password_hash) VALUES (?, ?, ?)",
                            (username.strip(), role, password_hash))
        return cursor.lastrowid


def list_members(database_path=None) -> list[dict]:
    with connect(database_path) as db:
        rows = db.execute("""SELECT m.id, m.username, m.role,
                           COALESCE(SUM(t.seconds), 0) - COALESCE((SELECT SUM(seconds_used) FROM usage_sessions u WHERE u.member_id=m.id), 0) AS seconds
                           FROM members m LEFT JOIN topups t ON t.member_id=m.id GROUP BY m.id ORDER BY m.id""").fetchall()
        return [dict(row) for row in rows]


def get_member(member_id: int, database_path=None) -> dict:
    with connect(database_path) as db:
        row = db.execute("SELECT id, username, role FROM members WHERE id = ?", (member_id,)).fetchone()
        if row is None:
            raise ValueError("해당 회원을 찾을 수 없습니다.")
        return dict(row)


def remaining_seconds(member_id: int, database_path=None) -> int | None:
    """관리자는 None(무제한), 일반 회원은 충전 초에서 사용 초를 뺀 값을 반환합니다."""
    member = get_member(member_id, database_path)
    if member["role"] == "admin":
        return None
    with connect(database_path) as db:
        topups = db.execute("SELECT COALESCE(SUM(seconds), 0) FROM topups WHERE member_id = ?", (member_id,)).fetchone()[0]
        used = db.execute("SELECT COALESCE(SUM(seconds_used), 0) FROM usage_sessions WHERE member_id = ?", (member_id,)).fetchone()[0]
        active = db.execute("SELECT started_at FROM usage_sessions WHERE member_id = ? AND ended_at IS NULL", (member_id,)).fetchone()
        running = 0
        if active:
            from datetime import datetime, timezone
            running = max(0, int((datetime.now(timezone.utc) - datetime.fromisoformat(active["started_at"])).total_seconds()))
        return max(0, topups - used - running)

