"""서비스 규칙을 임시 SQLite 데이터베이스로 검증합니다."""
import unittest
from pathlib import Path

from database import initialize_database
from services.account_service import add_member, remaining_seconds
from services.auth_service import authenticate
from services.payment_service import top_up
from services.time_service import start_session
from services.time_service import end_session


class ServiceTests(unittest.TestCase):
    def setUp(self):
        # 프로젝트 안의 테스트 전용 DB를 사용해 테스트를 격리합니다.
        self.db = Path(__file__).parent / "test.db"
        if self.db.exists():
            self.db.unlink()
        initialize_database(self.db)
        self.admin = add_member("admin", "admin", self.db, password="admin-test-password")
        self.user = add_member("minsu", "user", self.db, password="user-test-password")

    def tearDown(self):
        if self.db.exists():
            self.db.unlink()
        for suffix in ("-journal", "-wal", "-shm"):
            extra = Path(str(self.db) + suffix)
            if extra.exists():
                extra.unlink()

    def test_admin_has_unlimited_time_and_cannot_be_charged(self):
        self.assertIsNone(remaining_seconds(self.admin, self.db))
        with self.assertRaises(ValueError):
            top_up(self.admin, 1000, database_path=self.db)

    def test_one_thousand_won_adds_one_hour(self):
        self.assertEqual(top_up(self.user, 1000, database_path=self.db), 3600)
        self.assertEqual(remaining_seconds(self.user, self.db), 3600)

    def test_invalid_amount_is_rejected(self):
        with self.assertRaises(ValueError):
            top_up(self.user, 1500, database_path=self.db)

    def test_user_without_time_cannot_start(self):
        with self.assertRaises(ValueError):
            start_session(self.user, self.db)

    def test_charged_user_can_start(self):
        top_up(self.user, 1000, database_path=self.db)
        self.assertGreater(start_session(self.user, self.db), 0)

    def test_login_accepts_correct_password_and_rejects_wrong_password(self):
        self.assertEqual(authenticate("minsu", "user-test-password", self.db)["id"], self.user)
        with self.assertRaises(ValueError):
            authenticate("minsu", "wrong-password", self.db)

    def test_active_session_time_is_removed_from_live_balance(self):
        from database import connect
        from datetime import datetime, timedelta, timezone
        top_up(self.user, 1000, database_path=self.db)
        start_session(self.user, self.db)
        with connect(self.db) as db:
            started = (datetime.now(timezone.utc) - timedelta(seconds=73)).isoformat()
            db.execute("UPDATE usage_sessions SET started_at=? WHERE member_id=? AND ended_at IS NULL", (started, self.user))
        self.assertEqual(remaining_seconds(self.user, self.db), 3527)

    def test_session_end_never_charges_more_than_the_topup(self):
        from database import connect
        from datetime import datetime, timedelta, timezone
        top_up(self.user, 1000, database_path=self.db)
        session_id = start_session(self.user, self.db)
        with connect(self.db) as db:
            started = (datetime.now(timezone.utc) - timedelta(seconds=4000)).isoformat()
            db.execute("UPDATE usage_sessions SET started_at=? WHERE id=?", (started, session_id))
        self.assertEqual(end_session(session_id, self.db), 3600)
        self.assertEqual(remaining_seconds(self.user, self.db), 0)

    def test_existing_first_version_database_gets_password_column(self):
        from database import connect
        legacy_db = Path(__file__).parent / "legacy_test.db"
        if legacy_db.exists():
            legacy_db.unlink()
        try:
            with connect(legacy_db) as db:
                db.execute("CREATE TABLE members (id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE, role TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")
                db.execute("CREATE TABLE topups (id INTEGER PRIMARY KEY, member_id INTEGER NOT NULL, amount_won INTEGER NOT NULL, seconds INTEGER NOT NULL, note TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")
                db.execute("CREATE TABLE usage_sessions (id INTEGER PRIMARY KEY, member_id INTEGER NOT NULL, started_at TEXT NOT NULL, ended_at TEXT, seconds_used INTEGER NOT NULL DEFAULT 0)")
            initialize_database(legacy_db)
            with connect(legacy_db) as db:
                columns = {row["name"] for row in db.execute("PRAGMA table_info(members)")}
            self.assertIn("password_hash", columns)
        finally:
            if legacy_db.exists():
                legacy_db.unlink()


if __name__ == "__main__":
    unittest.main()

