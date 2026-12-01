"""비밀번호를 안전하게 저장하고 회원 로그인을 확인합니다."""
import hashlib
import hmac
import secrets

from database import connect

ITERATIONS = 310_000


def hash_password(password: str) -> str:
    if len(password) < 8:
        raise ValueError("비밀번호는 8자 이상으로 설정해 주세요.")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, ITERATIONS)
    return f"pbkdf2_sha256${ITERATIONS}${salt.hex()}${digest.hex()}"


def set_password(member_id: int, password: str, database_path=None) -> None:
    stored = hash_password(password)
    with connect(database_path) as db:
        cursor = db.execute("UPDATE members SET password_hash = ? WHERE id = ?", (stored, member_id))
        if cursor.rowcount == 0:
            raise ValueError("회원을 찾을 수 없습니다.")


def authenticate(username: str, password: str, database_path=None) -> dict:
    with connect(database_path) as db:
        row = db.execute("SELECT id, username, role, password_hash FROM members WHERE username = ?",
                         (username.strip(),)).fetchone()
    if row is None or not row["password_hash"]:
        raise ValueError("아이디 또는 비밀번호가 올바르지 않습니다.")
    try:
        algorithm, rounds, salt_hex, digest_hex = row["password_hash"].split("$")
        if algorithm != "pbkdf2_sha256":
            raise ValueError
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(rounds))
    except (ValueError, TypeError):
        raise ValueError("아이디 또는 비밀번호가 올바르지 않습니다.") from None
    if not hmac.compare_digest(expected, actual):
        raise ValueError("아이디 또는 비밀번호가 올바르지 않습니다.")
    return {"id": row["id"], "username": row["username"], "role": row["role"]}

