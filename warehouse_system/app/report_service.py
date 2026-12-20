import csv
from decimal import Decimal, ROUND_HALF_UP
from typing import List
from app.database import Database
from app.models import Product, PermissionDeniedError
from app.catalog_service import CatalogService
from app.auth_service import AuthService


class ReportService:
    def __init__(self, db: Database, catalog: CatalogService, auth: AuthService):
        self.db = db
        self.catalog = catalog
        self.auth = auth

    def search_products_by_name(self, query: str) -> List[Product]:
        self.auth._require_auth()
        if not isinstance(query, str) or not query.strip():
            raise ValueError("Поисковый запрос не может быть пустым.")
        q = query.strip().lower()
        return [p for p in self.catalog.list_all_products() if q in p.name.lower()]

    def calculate_total_inventory_value(self) -> Decimal:
        user = self.auth._require_auth()
        if user.role not in ("admin", "manager"):
            raise PermissionDeniedError("Финансовая оценка склада доступна только менеджеру и администратору.")
        total = sum(
            (p.price * Decimal(p.quantity) for p in self.catalog.list_all_products()),
            Decimal("0.00"),
        )
        return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    def export_stock_report_to_csv(self, filepath: str) -> str:
        user = self.auth._require_auth()
        if user.role not in ("admin", "manager"):
            raise PermissionDeniedError("Экспорт отчёта в CSV доступен только менеджеру и администратору.")

        products = self.catalog.list_all_products()
        with self.db.connect() as conn:
            cats = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM categories").fetchall()}
            sups = {r["id"]: r["name"] for r in conn.execute("SELECT id, name FROM suppliers").fetchall()}

        with open(filepath, mode="w", newline="", encoding="utf-8-sig") as file:
            writer = csv.writer(file, delimiter=";")
            writer.writerow(["ID", "Наименование", "Категория", "Поставщик", "Цена", "Остаток", "Мин. порог", "Статус"])
            for p in products:
                status = "ДЕФИЦИТ" if p.is_deficit() else "В норме"
                writer.writerow([
                    p.product_id, p.name, cats[p.category_id], sups[p.supplier_id],
                    f"{p.price:.2f}", p.quantity, p.min_stock, status
                ])
        self.auth.log_action(user.user_id, "EXPORT_CSV", f"Экспортирован отчёт в {filepath}")
        return filepath
