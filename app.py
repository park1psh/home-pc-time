"""HOME PC TIME의 로그인 및 관리자/사용자 대시보드."""
import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog
from pathlib import Path
import shutil

from database import initialize_database
from database import DATABASE_PATH
from services.account_service import add_member, list_members, remaining_seconds
from services.auth_service import authenticate, set_password
from services.payment_service import top_up
from services.time_service import active_session, end_session, start_session, usage_history


def format_time(seconds):
    if seconds is None:
        return "무제한"
    seconds = max(0, seconds)
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours:02}시간 {minutes:02}분 {secs:02}초"


class HomePcTimeApp:
    def __init__(self, root):
        self.root = root
        self.root.title("HOME PC TIME")
        self.root.geometry("900x820")
        self.member = None
        self.session = None
        self.timer_job = None
        self.show_login()

    def clear(self):
        if self.timer_job:
            self.root.after_cancel(self.timer_job)
            self.timer_job = None
        for child in self.root.winfo_children():
            child.destroy()

    def show_login(self):
        self.clear()
        members = list_members()
        if not members:
            self.first_admin_setup()
            return
        # 첫 버전에서 만들어진 관리자 계정은 비밀번호를 설정한 뒤 로그인합니다.
        admins = [m for m in members if m["role"] == "admin"]
        from database import connect
        with connect() as db:
            needs_setup = any(not db.execute("SELECT password_hash FROM members WHERE id=?", (a["id"],)).fetchone()[0] for a in admins)
        if needs_setup:
            messagebox.showinfo("초기 설정", "관리자 비밀번호를 먼저 설정해 주세요.")
            self.first_admin_setup(admins[0]["id"], admins[0]["username"])
            return
        ttk.Label(self.root, text="HOME PC TIME", font=("맑은 고딕", 22, "bold")).pack(pady=(75, 20))
        form = ttk.Frame(self.root)
        form.pack()
        ttk.Label(form, text="아이디").grid(row=0, column=0, padx=8, pady=8, sticky="e")
        ttk.Label(form, text="비밀번호").grid(row=1, column=0, padx=8, pady=8, sticky="e")
        username = ttk.Entry(form, width=28)
        password = ttk.Entry(form, width=28, show="●")
        username.grid(row=0, column=1, padx=8, pady=8)
        password.grid(row=1, column=1, padx=8, pady=8)
        def submit(_event=None):
            try:
                self.member = authenticate(username.get(), password.get())
                self.show_dashboard()
            except ValueError as error:
                messagebox.showerror("로그인 실패", str(error))
        ttk.Button(self.root, text="로그인", command=submit).pack(pady=12)
        password.bind("<Return>", submit)
        username.focus_set()

    def first_admin_setup(self, admin_id=None, username="admin"):
        self.clear()
        ttk.Label(self.root, text="관리자 계정 설정", font=("맑은 고딕", 20, "bold")).pack(pady=28)
        form = ttk.Frame(self.root)
        form.pack()
        ttk.Label(form, text="관리자 아이디").grid(row=0, column=0, padx=8, pady=8)
        name = ttk.Entry(form, width=28)
        name.insert(0, username)
        if admin_id:
            name.configure(state="disabled")
        name.grid(row=0, column=1, padx=8, pady=8)
        ttk.Label(form, text="새 비밀번호 (8자 이상)").grid(row=1, column=0, padx=8, pady=8)
        pw = ttk.Entry(form, width=28, show="●")
        pw.grid(row=1, column=1, padx=8, pady=8)
        ttk.Label(form, text="비밀번호 확인").grid(row=2, column=0, padx=8, pady=8)
        confirm = ttk.Entry(form, width=28, show="●")
        confirm.grid(row=2, column=1, padx=8, pady=8)
        def save():
            if pw.get() != confirm.get():
                messagebox.showerror("확인", "비밀번호가 서로 다릅니다.")
                return
            try:
                if admin_id:
                    set_password(admin_id, pw.get())
                else:
                    add_member(name.get(), "admin", password=pw.get())
                messagebox.showinfo("완료", "관리자 계정을 설정했습니다. 로그인해 주세요.")
                self.show_login()
            except (ValueError, Exception) as error:
                messagebox.showerror("설정 실패", str(error))
        ttk.Button(self.root, text="저장", command=save).pack(pady=18)

    def show_dashboard(self):
        self.clear()
        header = ttk.Frame(self.root, padding=12)
        header.pack(fill="x")
        title = "관리자 대시보드" if self.member["role"] == "admin" else "이용자 대시보드"
        ttk.Label(header, text=f"{title}  |  {self.member['username']}", font=("맑은 고딕", 16, "bold")).pack(side="left")
        ttk.Button(header, text="로그아웃", command=self.show_login).pack(side="right")
        self.balance_label = ttk.Label(self.root, text="잔여 시간: --", font=("맑은 고딕", 28, "bold"))
        self.balance_label.pack(pady=25)
        controls = ttk.Frame(self.root)
        controls.pack(pady=10)
        self.start_button = ttk.Button(controls, text="이용 시작", command=self.begin_use)
        self.start_button.grid(row=0, column=0, padx=8)
        self.stop_button = ttk.Button(controls, text="이용 종료", command=self.stop_use)
        self.stop_button.grid(row=0, column=1, padx=8)
        self.status_label = ttk.Label(self.root, text="이용 전", font=("맑은 고딕", 12))
        self.status_label.pack(pady=5)
        if self.member["role"] == "admin":
            ttk.Separator(self.root).pack(fill="x", padx=24, pady=16)
            self.admin_panel()
        else:
            ttk.Button(self.root, text="계좌이체 QR 보기", command=self.show_transfer_qr).pack(pady=8)
        self.refresh_timer()

    def begin_use(self):
        try:
            self.session = active_session(self.member["id"])
            if not self.session:
                start_session(self.member["id"])
                self.session = active_session(self.member["id"])
            self.refresh_timer()
        except ValueError as error:
            messagebox.showerror("이용을 시작할 수 없습니다", str(error))

    def stop_use(self):
        self.session = active_session(self.member["id"])
        if self.session:
            end_session(self.session["id"])
        self.session = None
        self.refresh_timer()

    def refresh_timer(self):
        self.session = active_session(self.member["id"])
        remaining = remaining_seconds(self.member["id"])
        self.balance_label.configure(text=f"잔여 시간: {format_time(remaining)}")
        if self.session:
            self.status_label.configure(text="이용 중 · 이 창을 켜 두면 시간이 1초마다 갱신됩니다.")
            self.start_button.configure(state="disabled")
            self.stop_button.configure(state="normal")
            if remaining is not None and remaining <= 0:
                end_session(self.session["id"])
                self.session = None
                self.status_label.configure(text="충전 시간이 소진되어 이용 세션을 종료했습니다.")
                messagebox.showinfo("이용 종료", "잔여 시간이 소진되었습니다. 관리자에게 충전을 요청해 주세요.")
        else:
            self.status_label.configure(text="이용 전")
            self.start_button.configure(state="normal" if remaining is None or remaining > 0 else "disabled")
            self.stop_button.configure(state="disabled")
        if self.member["role"] == "admin" and hasattr(self, "member_tree"):
            self.refresh_member_balances()
        self.timer_job = self.root.after(1000, self.refresh_timer)

    def admin_panel(self):
        buttons = ttk.Frame(self.root)
        buttons.pack(fill="x", padx=24)
        ttk.Button(buttons, text="회원 등록", command=self.create_member).pack(side="left", padx=4)
        ttk.Button(buttons, text="비밀번호 재설정", command=self.reset_member_password).pack(side="left", padx=4)
        ttk.Button(buttons, text="입금 확인 후 충전", command=self.charge_member).pack(side="left", padx=4)
        ttk.Button(buttons, text="계좌이체 QR 등록", command=self.register_transfer_qr).pack(side="left", padx=4)
        ttk.Label(self.root, text="회원 잔여 시간").pack(anchor="w", padx=28, pady=(10, 2))
        self.member_tree = ttk.Treeview(self.root, columns=("user", "role", "time"), show="headings", height=5)
        for key, label, width in (("user", "아이디", 220), ("role", "구분", 120), ("time", "잔여 시간", 280)):
            self.member_tree.heading(key, text=label)
            self.member_tree.column(key, width=width)
        self.member_tree.pack(fill="x", padx=24)
        ttk.Label(self.root, text="최근 이용 내역 (최대 100건)").pack(anchor="w", padx=28, pady=(10, 2))
        self.history_tree = ttk.Treeview(self.root, columns=("user", "start", "end", "used"), show="headings", height=5)
        for key, label, width in (("user", "회원", 120), ("start", "시작", 230), ("end", "종료", 230), ("used", "사용 초", 90)):
            self.history_tree.heading(key, text=label)
            self.history_tree.column(key, width=width)
        self.history_tree.pack(fill="x", padx=24, pady=(0, 12))
        self.refresh_admin_lists()

    def refresh_admin_lists(self):
        for tree in (self.member_tree, self.history_tree):
            for item in tree.get_children():
                tree.delete(item)
        for row in list_members():
            remaining = remaining_seconds(row["id"])
            label = "관리자" if row["role"] == "admin" else "일반 회원"
            self.member_tree.insert("", "end", iid=str(row["id"]), values=(row["username"], label, format_time(remaining)))
        for row in usage_history():
            self.history_tree.insert("", "end", values=(row["username"], row["started_at"][:19].replace("T", " "),
                                                         (row["ended_at"] or "이용 중")[:19].replace("T", " "), row["seconds_used"]))

    def refresh_member_balances(self):
        # 매초 행을 새로 만들면 선택 상태가 사라지므로 시간 열만 갱신합니다.
        for row in list_members():
            item_id = str(row["id"])
            if self.member_tree.exists(item_id):
                values = list(self.member_tree.item(item_id, "values"))
                values[2] = format_time(remaining_seconds(row["id"]))
                self.member_tree.item(item_id, values=values)

    def create_member(self):
        username = simpledialog.askstring("회원 등록", "새 회원 아이디:", parent=self.root)
        if not username:
            return
        password = simpledialog.askstring("회원 등록", "초기 비밀번호 (8자 이상):", show="●", parent=self.root)
        if not password:
            return
        try:
            add_member(username, "user", password=password)
            self.refresh_admin_lists()
            messagebox.showinfo("회원 등록", "일반 회원을 등록했습니다.")
        except Exception as error:
            messagebox.showerror("회원 등록 실패", str(error))

    def charge_member(self):
        selected = self.member_tree.selection()
        if not selected:
            messagebox.showwarning("회원 선택", "충전할 일반 회원을 먼저 선택해 주세요.")
            return
        member_id = int(selected[0])
        try:
            if next(m for m in list_members() if m["id"] == member_id)["role"] == "admin":
                raise ValueError("일반 회원만 충전할 수 있습니다.")
            amount = simpledialog.askinteger("충전 확인", "입금이 확인된 금액 (1,000원 단위):", minvalue=1000, parent=self.root)
            if amount is None:
                return
            top_up(member_id, amount, "관리자 입금 확인")
            self.refresh_admin_lists()
            messagebox.showinfo("충전 완료", f"{amount:,}원 입금을 확인하고 {amount // 1000}시간 충전했습니다.")
        except Exception as error:
            messagebox.showerror("충전 실패", str(error))

    def reset_member_password(self):
        selected = self.member_tree.selection()
        if not selected:
            messagebox.showwarning("회원 선택", "비밀번호를 재설정할 회원을 선택해 주세요.")
            return
        password = simpledialog.askstring("비밀번호 재설정", "새 비밀번호 (8자 이상):", show="●", parent=self.root)
        if not password:
            return
        try:
            set_password(int(selected[0]), password)
            messagebox.showinfo("비밀번호 재설정", "선택한 회원의 비밀번호를 변경했습니다.")
        except ValueError as error:
            messagebox.showerror("비밀번호 재설정 실패", str(error))

    @property
    def transfer_qr_path(self):
        return DATABASE_PATH.parent / "account_transfer_qr.png"

    def register_transfer_qr(self):
        source = filedialog.askopenfilename(
            title="카카오뱅크에서 저장한 계좌이체 QR 선택",
            filetypes=[("PNG 이미지", "*.png")],
        )
        if not source:
            return
        try:
            self.transfer_qr_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, self.transfer_qr_path)
            messagebox.showinfo("QR 등록", "일반 회원 화면에 계좌이체 QR을 표시하도록 등록했습니다. 입금 확인은 계속 수동으로 해야 합니다.")
        except OSError as error:
            messagebox.showerror("QR 등록 실패", str(error))

    def show_transfer_qr(self):
        if not self.transfer_qr_path.exists():
            messagebox.showinfo("계좌이체 QR", "관리자에게 카카오뱅크 계좌이체 QR 등록을 요청해 주세요.")
            return
        window = tk.Toplevel(self.root)
        window.title("계좌이체 QR")
        window.resizable(False, False)
        try:
            self.qr_image = tk.PhotoImage(file=str(self.transfer_qr_path))
            ttk.Label(window, text="카카오뱅크 계좌이체 QR", font=("맑은 고딕", 14, "bold")).pack(padx=20, pady=12)
            ttk.Label(window, image=self.qr_image).pack(padx=20, pady=8)
            ttk.Label(window, text="송금 후 관리자 확인이 완료되어야 시간이 충전됩니다.").pack(padx=20, pady=12)
        except tk.TclError:
            window.destroy()
            messagebox.showerror("QR 표시 실패", "선택한 파일을 PNG 이미지로 읽을 수 없습니다.")


def main():
    initialize_database()
    root = tk.Tk()
    HomePcTimeApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()

