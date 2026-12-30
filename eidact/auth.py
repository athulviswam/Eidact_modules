"""People, roles and sign-in, stored in Postgres.

Passwords are salted PBKDF2 hashes. Session tokens are random; only their
SHA-256 is stored. A user belongs to exactly one client (tenant), and that
link is the only way the app decides whose data someone sees.
"""
import base64
import hashlib
import hmac
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from .pg import one, q, tx
from .settings import SESSION_DAYS

SESSION_COOKIE = "eidact_session"
MAX_FAILS_PER_EMAIL = 8      # in 15 minutes
MAX_FAILS_PER_IP = 30


class TooManyAttempts(Exception):
    pass


@dataclass
class User:
    id: int
    email: str
    name: str
    role: str
    role_label: str
    approve_limit: float
    can: set = field(default_factory=set)
    store: str | None = None
    tenant_id: int = 0
    tenant_slug: str = ""
    tenant_name: str = ""
    must_change_password: bool = False

    @property
    def username(self) -> str:      # kept for the workflow rules and older screens
        return self.email

    def has(self, perm: str) -> bool:
        return perm in self.can

    def scope(self) -> dict:
        """The data this user may see. Store managers only see their store."""
        return {"store_code": self.store} if self.role == "store_manager" else {}

    def public(self) -> dict:
        return dict(email=self.email, username=self.email, name=self.name, role=self.role, role_label=self.role_label,
                    approve_limit=self.approve_limit, can=sorted(self.can), store=self.store,
                    company=self.tenant_name, tenant=self.tenant_slug, must_change_password=self.must_change_password)


def hash_password(password: str, iterations: int = 310_000) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return f"pbkdf2_sha256${iterations}${base64.b64encode(salt).decode()}${base64.b64encode(digest).decode()}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, it, salt, digest = stored.split("$")
        test = hashlib.pbkdf2_hmac("sha256", password.encode(), base64.b64decode(salt), int(it))
        return hmac.compare_digest(test, base64.b64decode(digest))
    except Exception:
        return False


def password_problem(pw: str) -> str | None:
    if len(pw) < 10:
        return "Use at least 10 characters"
    if pw.lower() in {"password123", "demo123456", "1234567890", "qwertyuiop"}:
        return "That password is too easy to guess"
    return None


def new_password() -> str:
    """A temporary password an admin can pass on. Easy to read aloud."""
    words = secrets.token_urlsafe(9).replace("-", "").replace("_", "")[:12]
    return f"{words[:4]}-{words[4:8]}-{words[8:12]}"


def make_user(row: dict) -> User:
    role = row["settings"]["roles"].get(row["role"])
    if not role:
        raise ValueError(f"Unknown role {row['role']}")
    return User(id=row["id"], email=row["email"], name=row["name"], role=row["role"], role_label=role["label"],
                approve_limit=float(role["approve_limit"]), can=set(role["can"]), store=row["store_code"],
                tenant_id=row["tenant_id"], tenant_slug=row["slug"], tenant_name=row["tenant_name"],
                must_change_password=row["must_change_password"])


USER_SQL = """SELECT u.*, t.slug, t.name AS tenant_name, t.settings FROM app_user u JOIN tenant t ON t.id = u.tenant_id
              WHERE u.active AND t.active"""


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def sign_in(email: str, password: str, ip: str | None = None) -> str | None:
    email = (email or "").strip().lower()
    with tx() as c:
        since = datetime.now(timezone.utc) - timedelta(minutes=15)
        fails = one(c, """SELECT count(*) FILTER (WHERE email = %s) AS by_email, count(*) FILTER (WHERE ip = %s) AS by_ip
                          FROM login_attempt WHERE NOT ok AND at > %s""", [email, ip, since])
        if fails["by_email"] >= MAX_FAILS_PER_EMAIL or (ip and fails["by_ip"] >= MAX_FAILS_PER_IP):
            raise TooManyAttempts("Too many failed sign-ins. Wait 15 minutes and try again.")
    with tx() as c:
        row = one(c, USER_SQL + " AND u.email = %s", [email])
        ok = bool(row) and check_password(password or "", row["password_hash"])
        c.execute("INSERT INTO login_attempt (email, ip, ok) VALUES (%s, %s, %s)", [email, ip, ok])
        if not ok:
            if row:
                c.execute("""INSERT INTO audit_log (tenant_id, user_id, user_name, role, action, detail, ip)
                             VALUES (%s, %s, %s, %s, 'sign_in_failed', 'Wrong password', %s)""",
                          [row["tenant_id"], row["id"], row["name"], row["role"], ip])
            return None
        token = secrets.token_urlsafe(32)
        c.execute("INSERT INTO session (token_hash, user_id, expires_at, ip) VALUES (%s, %s, %s, %s)",
                  [_hash_token(token), row["id"], datetime.now(timezone.utc) + timedelta(days=SESSION_DAYS), ip])
        c.execute("UPDATE app_user SET last_login_at = now() WHERE id = %s", [row["id"]])
        c.execute("DELETE FROM session WHERE expires_at < now()")
        c.execute("DELETE FROM login_attempt WHERE at < now() - interval '30 days'")
        return token


def sign_out(token: str | None):
    if token:
        with tx() as c:
            c.execute("DELETE FROM session WHERE token_hash = %s", [_hash_token(token)])


def user_for_token(token: str | None) -> User | None:
    if not token or len(token) > 100:
        return None
    with tx() as c:
        row = one(c, USER_SQL.replace("FROM app_user u", "FROM session s JOIN app_user u ON u.id = s.user_id")
                  + " AND s.token_hash = %s AND s.expires_at > now()", [_hash_token(token)])
    return make_user(row) if row else None


def get_user(email: str) -> User | None:
    with tx() as c:
        row = one(c, USER_SQL + " AND u.email = %s", [email.strip().lower()])
    return make_user(row) if row else None


def set_password(user_id: int, password: str, must_change: bool = False, keep_session: str | None = None):
    """Change a password and end every other session of that person."""
    with tx() as c:
        c.execute("UPDATE app_user SET password_hash = %s, must_change_password = %s WHERE id = %s",
                  [hash_password(password), must_change, user_id])
        c.execute("DELETE FROM session WHERE user_id = %s AND token_hash <> %s",
                  [user_id, _hash_token(keep_session) if keep_session else ""])


def create_user(tenant_id: int, email: str, name: str, role: str, store: str | None = None,
                password: str | None = None) -> tuple[dict, str]:
    """Returns the new user and their temporary password (shown once)."""
    email = email.strip().lower()
    if "@" not in email or len(email) > 200:
        raise ValueError("Enter a valid email address")
    temp = password or new_password()
    with tx() as c:
        t = one(c, "SELECT settings FROM tenant WHERE id = %s", [tenant_id])
        if role not in t["settings"]["roles"]:
            raise ValueError(f"Unknown role: {role}")
        if role == "store_manager" and not store:
            raise ValueError("A store manager needs a store code")
        if one(c, "SELECT 1 FROM app_user WHERE email = %s", [email]):
            raise ValueError("Someone with that email already has an account")
        row = one(c, """INSERT INTO app_user (tenant_id, email, name, role, store_code, password_hash, must_change_password)
                        VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id, email, name, role, store_code""",
                  [tenant_id, email, name.strip(), role, store if role == "store_manager" else None,
                   hash_password(temp), password is None])
    return row, temp


def team(tenant_id: int) -> list[dict]:
    with tx() as c:
        return q(c, """SELECT id, email, name, role, store_code, active, last_login_at, created_at
                       FROM app_user WHERE tenant_id = %s ORDER BY active DESC, role, name""", [tenant_id])
