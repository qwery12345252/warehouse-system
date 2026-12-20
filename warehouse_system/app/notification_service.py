from datetime import datetime
from typing import List
from app.database import Database
from app.models import Notification, User, PermissionDeniedError


class NotificationService:
    def __init__(self, db: Database):
        self.db = db

    def create_notification(self, user_id: int, event_type: str, message: str) -> Notification:
        now = datetime.now().isoformat(timespec="seconds")
        with self.db.connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO notifications (user_id, event_type, message, is_read, created_at)
                VALUES (?, ?, ?, 0, ?)
                """,
                (user_id, event_type, message, now),
            )
            nid = cur.lastrowid
        return Notification(nid, user_id, event_type, message, False, now)

    def notify_role(self, role: str, event_type: str, message: str) -> int:
        """Отправляет уведомление всем активным пользователям указанной роли."""
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT id FROM users WHERE role = ? AND is_active = 1", (role,)
            ).fetchall()
        for r in rows:
            self.create_notification(r["id"], event_type, message)
        return len(rows)

    def get_user_notifications(self, actor: User, target_user_id: int, only_unread: bool = False) -> List[Notification]:
        if actor.user_id != target_user_id and actor.role != "admin":
            raise PermissionDeniedError("Нельзя просматривать уведомления другого пользователя.")

        query = "SELECT * FROM notifications WHERE user_id = ?"
        params = [target_user_id]
        if only_unread:
            query += " AND is_read = 0"
        query += " ORDER BY id DESC"

        with self.db.connect() as conn:
            rows = conn.execute(query, params).fetchall()

        return [
            Notification(
                notification_id=r["id"],
                user_id=r["user_id"],
                event_type=r["event_type"],
                message=r["message"],
                is_read=bool(r["is_read"]),
                created_at=r["created_at"],
            )
            for r in rows
        ]

    def get_unread_count(self, actor: User) -> int:
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM notifications WHERE user_id = ? AND is_read = 0",
                (actor.user_id,),
            ).fetchone()
        return int(row["cnt"])

    def mark_as_read(self, actor: User, notification_id: int) -> None:
        with self.db.connect() as conn:
            row = conn.execute("SELECT user_id FROM notifications WHERE id = ?", (notification_id,)).fetchone()
            if not row:
                raise KeyError(f"Уведомление ID {notification_id} не найдено.")
            if row["user_id"] != actor.user_id:
                raise PermissionDeniedError("Нельзя изменить статус чужого уведомления.")
            conn.execute("UPDATE notifications SET is_read = 1 WHERE id = ?", (notification_id,))

    def mark_all_as_read(self, actor: User) -> int:
        with self.db.connect() as conn:
            cur = conn.execute(
                "UPDATE notifications SET is_read = 1 WHERE user_id = ? AND is_read = 0",
                (actor.user_id,),
            )
            return cur.rowcount
