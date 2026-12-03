"""Stand-ins for Supabase login and the database. Usernames are invented."""

from preppath.auth.accounts import AuthError, MESSAGES, User
from preppath.store import StoreError, Usage

CODE = "246810"


class FakeAccounts:
    """Accounts with codes and passwords kept in memory."""

    def __init__(self):
        self.passwords: dict[str, str] = {}
        self.codes: dict[str, str] = {}
        self.sent: list[str] = []
        self.signed_in: User | None = None
        self.client = object()  # passed to the (fake) store
        self.alive = True  # False: Supabase no longer knows the session

    def send_code(self, email):
        self.sent.append(email)
        self.codes[email] = CODE

    def verify_code(self, email, code):
        if self.codes.get(email) != code:
            raise AuthError(MESSAGES["otp_expired"])
        del self.codes[email]
        self.signed_in = User("id-" + email, email)
        return self.signed_in

    def set_password(self, password):
        if self.signed_in is None:
            raise AuthError(MESSAGES["session_not_found"])
        self.passwords[self.signed_in.email] = password

    def sign_in(self, email, password):
        if self.passwords.get(email) != password:
            raise AuthError(MESSAGES["invalid_credentials"])
        self.signed_in = User("id-" + email, email)
        return self.signed_in

    def sign_out(self):
        self.signed_in = None

    def current_user(self):
        return self.signed_in if self.alive else None


class FakeStore:
    def __init__(self, cap=3, fail=False):
        self.cap, self.fail = cap, fail
        self.used = 0
        self.students: list[str] = []
        self.reports: list[tuple] = []
        self.errors: list[tuple] = []

    def save_student(self, username):
        self.students.append(username)

    def use_message(self):
        if self.fail:
            raise StoreError("The PrepPath database could not be reached. Try again in a minute.")
        if self.used >= self.cap:
            return Usage(False, self.cap, self.cap)
        self.used += 1
        return Usage(True, self.used, self.cap)

    def save_report(self, course_code, question, reply, sources, note):
        self.reports.append((course_code, question, reply, sources, note))

    def log_error(self, kind, detail):
        self.errors.append((kind, detail))

    topic_rows: list = []  # set by a test; the course data every student reads
    question_rows: list = []
    lesson_rows: list = []

    def topics(self):
        if self.fail:
            raise StoreError("The PrepPath database could not be reached. Try again in a minute.")
        return self.topic_rows

    def questions(self, course_code):
        return [q for q in self.question_rows if q["course_code"] == course_code]

    def lessons(self, course_code):
        return [r for r in self.lesson_rows if r["course_code"] == course_code]
