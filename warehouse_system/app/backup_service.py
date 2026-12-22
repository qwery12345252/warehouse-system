import os
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Dict, List
from app.database import Database
from app.models import PermissionDeniedError
from app.auth_service import AuthService

REQUIRED_TABLES = {"users", "categories", "suppliers", "products", "stock_movements", "notifications", "audit_logs"}

class BackupService:
    def __init__(self, db: Database, auth: AuthService, backup_dir: str = "backups"):
        self.db = db
        self.auth = auth
        self.backup_dir = Path(backup_dir)
        self.backup_dir.mkdir(parents=True, exist_ok=True)

    def _require_admin(self):
        user = self.auth._require_auth()
        if user.role != "admin":
            raise PermissionDeniedError("Управление резервными копиями доступно только администратору.")
        return user

    def create_backup(self, prefix: str = "backup") -> Dict[str, Any]:
        """Создаёт резервную копию БД с отметкой даты и времени."""
        user = self._require_admin()
        ts = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        filename = f"{prefix}_{ts}.db"
        target_path = self.backup_dir / filename

        with self.db.connect() as src_conn:
            dst_conn = sqlite3.connect(str(target_path))
            try:
                src_conn.backup(dst_conn)
            finally:
                dst_conn.close()

        self.auth.log_action(
            user.user_id, "CREATE_BACKUP", f"Создана резервная копия '{filename}'", "Backup", filename, "SUCCESS"
        )
        return {
            "filename": filename,
            "path": str(target_path),
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "size_bytes": target_path.stat().st_size,
        }

    def list_backups(self) -> List[Dict[str, Any]]:
        """Возвращает список доступных резервных копий, отсортированный от новых к старым."""
        self._require_admin()
        backups = []
        for file in sorted(self.backup_dir.glob("*.db"), key=lambda p: p.stat().st_mtime, reverse=True):
            stat = file.stat()
            backups.append({
                "filename": file.name,
                "created_at": datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds"),
                "size_kb": round(stat.st_size / 1024, 2),
            })
        return backups

    def validate_backup_file(self, backup_path: Path) -> bool:
        """Проверяет существование, целостность SQLite и наличие всех таблиц проекта."""
        if not backup_path.exists() or not backup_path.is_file() or backup_path.stat().st_size == 0:
            raise ValueError("Файл резервной копии отсутствует или пуст.")
        try:
            conn = sqlite3.connect(str(backup_path))
            try:
                check = conn.execute("PRAGMA integrity_check;").fetchone()
                if not check or check[0] != "ok":
                    raise ValueError("Файл резервной копии повреждён (ошибка integrity_check).")
                tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()}
                missing = REQUIRED_TABLES - tables
                if missing:
                    raise ValueError(f"В резервной копии отсутствуют обязательные таблицы: {', '.join(sorted(missing))}.")
            finally:
                conn.close()
        except sqlite3.DatabaseError as e:
            raise ValueError(f"Файл не является корректной базой данных SQLite: {e}")
        return True

    def restore_backup(self, filename: str) -> Dict[str, Any]:
        """Создаёт копию текущего состояния и восстанавливает БД из выбранной копии."""
        user = self._require_admin()
        safe_name = os.path.basename(filename)
        backup_path = self.backup_dir / safe_name

        # 1. Проверка корректности выбранной копии
        self.validate_backup_file(backup_path)

        # 2. Создание дополнительной копии текущего состояния перед восстановлением
        safety_backup = self.create_backup(prefix="pre_restore")

        # 3. Восстановление из выбранного файла через sqlite3.backup
        src_conn = sqlite3.connect(str(backup_path))
        try:
            with self.db.connect() as dst_conn:
                src_conn.backup(dst_conn)
        finally:
            src_conn.close()

        self.auth.log_action(
            user.user_id,
            "RESTORE_BACKUP",
            f"База восстановлена из '{safe_name}' (страховочная копия: '{safety_backup['filename']}')",
            "Backup",
            safe_name,
            "SUCCESS",
        )
        return {
            "restored_from": safe_name,
            "safety_backup": safety_backup["filename"],
        }
