import csv
import io
import json
from decimal import Decimal, InvalidOperation
from typing import Any, Dict, List, Tuple
from app.database import Database
from app.models import Product, PermissionDeniedError
from app.auth_service import AuthService
from app.catalog_service import CatalogService

REQUIRED_FIELDS = {"product_id", "name", "category_id", "supplier_id", "price", "min_stock"}

class ImportService:
    def __init__(self, db: Database, catalog: CatalogService, auth: AuthService):
        self.db = db
        self.catalog = catalog
        self.auth = auth

    def _require_importer(self):
        user = self.auth._require_auth()
        if user.role not in ("admin", "manager"):
            raise PermissionDeniedError("Импорт товаров доступен только администратору и менеджеру.")
        return user

    def _parse_raw_records(self, filename: str, raw_bytes: bytes) -> List[Tuple[int, Dict[str, Any]]]:
        lower_name = filename.lower().strip()
        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError:
            raise ValueError("Файл должен быть в кодировке UTF-8.")

        if not text.strip():
            raise ValueError("Загруженный файл пуст.")

        if lower_name.endswith(".csv"):
            sample = text[:1024]
            delimiter = ";" if sample.count(";") >= sample.count(",") else ","
            reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
            if not reader.fieldnames:
                raise ValueError("Не удалось прочитать заголовки CSV-файла.")
            missing = REQUIRED_FIELDS - {f.strip() for f in reader.fieldnames if f}
            if missing:
                raise ValueError(f"В структуре файла отсутствуют обязательные столбцы: {', '.join(sorted(missing))}.")
            return [(idx, {k.strip(): (v.strip() if isinstance(v, str) else v) for k, v in row.items() if k}) for idx, row in enumerate(reader, start=2)]

        elif lower_name.endswith(".json"):
            try:
                data = json.loads(text)
            except json.JSONDecodeError as e:
                raise ValueError(f"Ошибка синтаксиса JSON: {e}")
            if not isinstance(data, list) or not data:
                raise ValueError("JSON-файл должен содержать непустой массив объектов.")
            records = []
            for idx, item in enumerate(data, start=1):
                if not isinstance(item, dict):
                    raise ValueError(f"Запись №{idx} в JSON не является объектом.")
                missing = REQUIRED_FIELDS - set(item.keys())
                if missing:
                    raise ValueError(f"В записи №{idx} отсутствуют обязательные поля: {', '.join(sorted(missing))}.")
                records.append((idx, item))
            return records
        else:
            raise ValueError("Неподдерживаемый формат файла. Разрешены только .csv и .json.")

    def preview_import(self, filename: str, raw_bytes: bytes) -> Dict[str, Any]:
        """Анализирует файл, разделяет записи на валидные и отклонённые с указанием причин."""
        self._require_importer()
        rows = self._parse_raw_records(filename, raw_bytes)

        with self.db.connect() as conn:
            existing_ids = {r["id"] for r in conn.execute("SELECT id FROM products").fetchall()}
            valid_cats = {r["id"] for r in conn.execute("SELECT id FROM categories").fetchall()}
            valid_sups = {r["id"] for r in conn.execute("SELECT id FROM suppliers").fetchall()}

        seen_in_file = set()
        valid_records: List[Dict[str, Any]] = []
        errors: List[Dict[str, Any]] = []

        for line_num, row in rows:
            try:
                # 1. Проверка обязательных полей на пустоту
                for field in REQUIRED_FIELDS:
                    val = row.get(field)
                    if val is None or str(val).strip() == "":
                        raise ValueError(f"Не заполнено обязательное поле '{field}'.")

                # 2. Проверка типов данных
                try:
                    pid = int(str(row["product_id"]).strip())
                    cat_id = int(str(row["category_id"]).strip())
                    sup_id = int(str(row["supplier_id"]).strip())
                    min_stock = int(str(row["min_stock"]).strip())
                except ValueError:
                    raise ValueError("Поля product_id, category_id, supplier_id и min_stock должны быть целыми числами.")

                if "quantity" in row and str(row["quantity"]).strip() not in ("", "0"):
                    raise ValueError("Бизнес-правило: нельзя импортировать товар с ненулевым остатком напрямую.")

                try:
                    price = Decimal(str(row["price"]).strip().replace(",", "."))
                except InvalidOperation:
                    raise ValueError(f"Некорректный формат цены: '{row['price']}'.")

                name = str(row["name"]).strip()
                if not name:
                    raise ValueError("Название товара не может быть пустым.")
                if pid <= 0 or min_stock < 0 or price < Decimal("0"):
                    raise ValueError("ID должен быть > 0, а цена и минимальный остаток >= 0.")

                # 3. Проверка дубликатов (в БД и внутри файла)
                if pid in existing_ids:
                    raise ValueError(f"Дубликат: товар с ID {pid} уже существует в базе данных.")
                if pid in seen_in_file:
                    raise ValueError(f"Дубликат: товар с ID {pid} повторяется в загружаемом файле.")

                # 4. Проверка ссылочной целостности
                if cat_id not in valid_cats:
                    raise ValueError(f"Категория с ID {cat_id} не найдена в справочнике.")
                if sup_id not in valid_sups:
                    raise ValueError(f"Поставщик с ID {sup_id} не найден в справочнике.")

                # Валидация через доменную модель
                Product(pid, name, cat_id, sup_id, price, min_stock)

                seen_in_file.add(pid)
                valid_records.append({
                    "line": line_num,
                    "product_id": pid,
                    "name": name,
                    "category_id": cat_id,
                    "supplier_id": sup_id,
                    "price": f"{price:.2f}",
                    "min_stock": min_stock,
                })
            except ValueError as e:
                errors.append({"line": line_num, "raw": str(row), "reason": str(e)})

        return {
            "filename": filename,
            "total_rows": len(rows),
            "valid_count": len(valid_records),
            "error_count": len(errors),
            "valid_records": valid_records,
            "errors": errors,
        }

    def execute_import(self, preview_result: Dict[str, Any]) -> Dict[str, Any]:
        """Сохраняет подтверждённые валидные записи в БД и фиксирует результат в журнале."""
        user = self._require_importer()
        imported = 0
        runtime_errors = list(preview_result["errors"])

        for rec in preview_result["valid_records"]:
            try:
                prod = Product(
                    product_id=rec["product_id"],
                    name=rec["name"],
                    category_id=rec["category_id"],
                    supplier_id=rec["supplier_id"],
                    price=Decimal(rec["price"]),
                    min_stock=rec["min_stock"],
                )
                self.catalog.add_product(prod)
                imported += 1
            except Exception as e:
                runtime_errors.append({"line": rec["line"], "raw": str(rec), "reason": str(e)})

        self.auth.log_action(
            user.user_id,
            "IMPORT_DATA",
            f"Импорт из '{preview_result['filename']}': загружено {imported}, отклонено {len(runtime_errors)}",
            "Product",
            preview_result["filename"],
            "SUCCESS" if imported > 0 else "WARNING",
        )
        return {
            "imported_count": imported,
            "rejected_count": len(runtime_errors),
            "errors": runtime_errors,
        }
