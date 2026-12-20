import hashlib
import os
import sqlite3
from datetime import datetime
from typing import Dict, List, Optional
from app.database import Database
from app.models import User, AuditLog, VALID_ROLES, PermissionDeniedError
from app.notification_service import NotificationService


def hash_password(password: str, salt: Optional[bytes] = None) -> str:
    if not isinstance(password, str) or len(password) < 6:
        raise ValueError("Пароль должен содержать минимум 6 символов.")
    if salt is None:
        salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100_000)
    return f"{salt.hex()}:{dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        salt_hex, dk_hex = stored_hash.split(":")
        salt = bytes.fromhex(salt_hex)
        expected = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 100_000).hex()
        return expected == dk_hex
    except Exception:
        return False


class AuthService:
    def __init__(self, db: Database, notifications: NotificationService):
        self.db = db
        self.notifications = notifications
        self.current_user: Optional[User] = None

    def _require_auth(self) -> User:
        if self.current_user is None:
            raise PermissionDeniedError("Требуется авторизация в системе.")
        return self.current_user

    def _require_admin(self) -> User:
        user = self._require_auth()
        if user.role != "admin":
            raise PermissionDeniedError("Доступ разрешён только администратору.")
        return user

    def log_action(self, user_id: int, action: str, details: str = "") -> None:
        now = datetime.now().isoformat(timespec="seconds")
        with self.db.connect() as conn:
            conn.execute(
                "INSERT INTO audit_logs (user_id, action, details, timestamp) VALUES (?, ?, ?, ?)",
                (user_id, action, details, now),
            )

    def _row_to_user(self, row: sqlite3.Row) -> User:
        return User(
            user_id=row["id"],
            username=row["username"],
            full_name=row["full_name"],
            email=row["email"],
            role=row["role"],
            is_active=bool(row["is_active"]),
            created_at=row["created_at"],
        )

    # --- 1. Управление учётными записями ---
    def register_user(
        self,
        username: str,
        password: str,
        full_name: str,
        email: str,
        role: str = "storekeeper",
    ) -> User:
        if not username or not username.strip():
            raise ValueError("Логин не может быть пустым.")
        if role not in VALID_ROLES:
            raise ValueError(f"Недопустимая роль: {role}. Доступны: {VALID_ROLES}")
        if "@" not in email:
            raise ValueError("Некорректный email.")

        clean_username = username.strip().lower()
        pwd_hash = hash_password(password)
        now = datetime.now().isoformat(timespec="seconds")

        try:
            with self.db.connect() as conn:
                cur = conn.execute(
                    """
                    INSERT INTO users (username, password_hash, full_name, email, role, is_active, created_at)
                    VALUES (?, ?, ?, ?, ?, 1, ?)
                    """,
                    (clean_username, pwd_hash, full_name.strip(), email.strip(), role, now),
                )
                uid = cur.lastrowid
        except sqlite3.IntegrityError:
            raise ValueError(f"Пользователь с логином '{clean_username}' уже существует.")

        self.log_action(uid, "REGISTER", f"Создана учётная запись с ролью {role}")
        self.notifications.create_notification(
            uid, "WELCOME", f"Добро пожаловать, {full_name.strip()}! Ваша роль: {role}."
        )
        return User(uid, clean_username, full_name.strip(), email.strip(), role, True, now)

    def login(self, username: str, password: str) -> User:
        clean_username = username.strip().lower()
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE username = ?", (clean_username,)).fetchone()

        if not row or not verify_password(password, row["password_hash"]):
            raise ValueError("Неверный логин или пароль.")

        if not bool(row["is_active"]):
            raise PermissionDeniedError("Учётная запись заблокирована администратором.")

        user = self._row_to_user(row)
        self.current_user = user
        self.log_action(user.user_id, "LOGIN", "Успешный вход в систему")
        return user

    def logout(self) -> None:
        if self.current_user:
            self.log_action(self.current_user.user_id, "LOGOUT", "Выход из системы")
            self.current_user = None

    def update_profile(self, target_user_id: int, full_name: str, email: str) -> User:
        actor = self._require_auth()
        if actor.user_id != target_user_id and actor.role != "admin":
            raise PermissionDeniedError("Нельзя редактировать профиль другого пользователя.")
        if not full_name.strip() or "@" not in email:
            raise ValueError("Некорректное имя или email.")

        with self.db.connect() as conn:
            cur = conn.execute(
                "UPDATE users SET full_name = ?, email = ? WHERE id = ?",
                (full_name.strip(), email.strip(), target_user_id),
            )
            if cur.rowcount == 0:
                raise KeyError(f"Пользователь ID {target_user_id} не найден.")
            row = conn.execute("SELECT * FROM users WHERE id = ?", (target_user_id,)).fetchone()

        updated = self._row_to_user(row)
        if actor.user_id == target_user_id:
            self.current_user = updated
        self.log_action(actor.user_id, "UPDATE_PROFILE", f"Обновлён профиль пользователя ID {target_user_id}")
        return updated

    def change_password(self, old_password: str, new_password: str) -> None:
        actor = self._require_auth()
        with self.db.connect() as conn:
            row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (actor.user_id,)).fetchone()
            if not verify_password(old_password, row["password_hash"]):
                raise ValueError("Текущий пароль указан неверно.")
            new_hash = hash_password(new_password)
            conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (new_hash, actor.user_id))

        self.log_action(actor.user_id, "CHANGE_PASSWORD", "Пользователь изменил свой пароль")
        self.notifications.create_notification(actor.user_id, "SECURITY", "Ваш пароль был успешно изменён.")

    # --- 4. Административная панель ---
    def list_users(self, search_query: str = "") -> List[User]:
        self._require_admin()
        q = f"%{search_query.strip().lower()}%"
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM users WHERE username LIKE ? OR LOWER(full_name) LIKE ? ORDER BY id",
                (q, q),
            ).fetchall()
        return [self._row_to_user(r) for r in rows]

    def _count_active_admins(self) -> int:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM users WHERE role = 'admin' AND is_active = 1"
            ).fetchone()
        return int(row["cnt"])

    def change_user_role(self, target_user_id: int, new_role: str) -> User:
        admin = self._require_admin()
        if new_role not in VALID_ROLES:
            raise ValueError(f"Недопустимая роль: {new_role}")

        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (target_user_id,)).fetchone()
            if not row:
                raise KeyError(f"Пользователь ID {target_user_id} не найден.")

            if row["role"] == "admin" and new_role != "admin" and row["is_active"] == 1:
                if self._count_active_admins() <= 1:
                    raise RuntimeError("Нельзя снять роль администратора с последнего активного администратора.")

            conn.execute("UPDATE users SET role = ? WHERE id = ?", (new_role, target_user_id))
            updated_row = conn.execute("SELECT * FROM users WHERE id = ?", (target_user_id,)).fetchone()

        self.log_action(admin.user_id, "CHANGE_ROLE", f"Пользователю ID {target_user_id} назначена роль '{new_role}'")
        self.notifications.create_notification(
            target_user_id, "ROLE_CHANGED", f"Администратор изменил вашу роль на '{new_role}'."
        )
        return self._row_to_user(updated_row)

    def set_user_active(self, target_user_id: int, is_active: bool) -> User:
        admin = self._require_admin()
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (target_user_id,)).fetchone()
            if not row:
                raise KeyError(f"Пользователь ID {target_user_id} не найден.")

            if not is_active and row["role"] == "admin" and row["is_active"] == 1:
                if self._count_active_admins() <= 1:
                    raise RuntimeError("Нельзя заблокировать последнего активного администратора.")

            conn.execute("UPDATE users SET is_active = ? WHERE id = ?", (1 if is_active else 0, target_user_id))
            updated_row = conn.execute("SELECT * FROM users WHERE id = ?", (target_user_id,)).fetchone()

        status_text = "разблокирован" if is_active else "заблокирован"
        self.log_action(admin.user_id, "USER_STATUS", f"Пользователь ID {target_user_id} {status_text}")
        return self._row_to_user(updated_row)

    def get_user_audit_logs(self, target_user_id: Optional[int] = None) -> List[AuditLog]:
        self._require_admin()
        with self.db.connect() as conn:
            if target_user_id is not None:
                rows = conn.execute(
                    "SELECT * FROM audit_logs WHERE user_id = ? ORDER BY id DESC",
                    (target_user_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM audit_logs ORDER BY id DESC"
                ).fetchall()

        return [
            AuditLog(r["id"], r["user_id"], r["action"], r["details"], r["timestamp"])
            for r in rows
        ]

    def get_users_statistics(self) -> Dict[str, int]:
        self._require_admin()
        with self.db.connect() as conn:
            total = conn.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
            active = conn.execute("SELECT COUNT(*) AS c FROM users WHERE is_active = 1").fetchone()["c"]
            blocked = conn.execute("SELECT COUNT(*) AS c FROM users WHERE is_active = 0").fetchone()["c"]
            admins = conn.execute("SELECT COUNT(*) AS c FROM users WHERE role = 'admin'").fetchone()["c"]
            storekeepers = conn.execute("SELECT COUNT(*) AS c FROM users WHERE role = 'storekeeper'").fetchone()["c"]
            managers = conn.execute("SELECT COUNT(*) AS c FROM users WHERE role = 'manager'").fetchone()["c"]

        return {
            "total_users": total,
            "active_users": active,
            "blocked_users": blocked,
            "admins": admins,
            "storekeepers": storekeepers,
            "managers": managers,
        }
