"""이용 세션을 기록하고 시간이 남은 경우에만 이용을 허용합니다."""
from datetime import datetime, timezone
from database import connect
from services.account_service import get_member, remaining_seconds


def start_session(member_id: int, database_path=None) -> int:
    member = get_member(member_id, database_path)
    if member["role"] == "user" and remaining_seconds(member_id, database_path) <= 0:
        raise ValueError("잔여 시간이 없습니다. 관리자에게 충전을 요청해 주세요.")
    with connect(database_path) as db:
        active = db.execute("SELECT id FROM usage_sessions WHERE member_id = ? AND ended_at IS NULL", (member_id,)).fetchone()
        if active:
            raise ValueError("이미 이용 중인 세션이 있습니다.")
        cursor = db.execute("INSERT INTO usage_sessions(member_id, started_at) VALUES (?, ?)",
                             (member_id, datetime.now(timezone.utc).isoformat()))
        return cursor.lastrowid


def end_session(session_id: int, database_path=None) -> int:
    """세션 종료 시 이용 초를 기록합니다. 관리자 세션도 내역을 남깁니다."""
    with connect(database_path) as db:
        row = db.execute("SELECT * FROM usage_sessions WHERE id = ?", (session_id,)).fetchone()
        if row is None or row["ended_at"] is not None:
            raise ValueError("진행 중인 세션을 찾을 수 없습니다.")
        started = datetime.fromisoformat(row["started_at"])
        elapsed = max(0, int((datetime.now(timezone.utc) - started).total_seconds()))
        member = db.execute("SELECT role FROM members WHERE id = ?", (row["member_id"],)).fetchone()
        if member["role"] == "admin":
            used = 0
        else:
            # 잔액은 0 아래로 내려가지 않게 충전 총량과 기존 사용량으로 차감 상한을 계산합니다.
            credited = db.execute("SELECT COALESCE(SUM(seconds), 0) FROM topups WHERE member_id = ?",
                                  (row["member_id"],)).fetchone()[0]
            already_used = db.execute("SELECT COALESCE(SUM(seconds_used), 0) FROM usage_sessions WHERE member_id = ?",
                                      (row["member_id"],)).fetchone()[0]
            used = min(elapsed, max(0, credited - already_used))
        db.execute("UPDATE usage_sessions SET ended_at = ?, seconds_used = ? WHERE id = ?",
                   (datetime.now(timezone.utc).isoformat(), used, session_id))
        return used


def active_session(member_id: int, database_path=None):
    with connect(database_path) as db:
        row = db.execute("SELECT id, started_at FROM usage_sessions WHERE member_id = ? AND ended_at IS NULL",
                         (member_id,)).fetchone()
        return dict(row) if row else None


def usage_history(database_path=None) -> list[dict]:
    with connect(database_path) as db:
        rows = db.execute("""SELECT u.id, m.username, u.started_at, u.ended_at, u.seconds_used
                            FROM usage_sessions u JOIN members m ON m.id=u.member_id
                            ORDER BY u.id DESC LIMIT 100""").fetchall()
        return [dict(row) for row in rows]

