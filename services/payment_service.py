"""관리자가 입금을 확인한 뒤 충전 내역을 기록합니다."""
from database import connect
from services.account_service import get_member

RATE_WON_PER_HOUR = 1000
SECONDS_PER_HOUR = 3600


def top_up(member_id: int, amount_won: int, note: str = "관리자 입금 확인", database_path=None) -> int:
    if amount_won <= 0 or amount_won % RATE_WON_PER_HOUR:
        raise ValueError("충전 금액은 1,000원 단위의 양수여야 합니다.")
    if get_member(member_id, database_path)["role"] == "admin":
        raise ValueError("관리자 계정은 무료 무제한이므로 충전할 수 없습니다.")
    seconds = amount_won // RATE_WON_PER_HOUR * SECONDS_PER_HOUR
    with connect(database_path) as db:
        db.execute("INSERT INTO topups(member_id, amount_won, seconds, note) VALUES (?, ?, ?, ?)",
                   (member_id, amount_won, seconds, note))
    return seconds

