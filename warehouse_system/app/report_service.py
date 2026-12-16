import csv
from decimal import Decimal, ROUND_HALF_UP
from typing import List
from app.models import Product
from app.catalog_service import CatalogService


class ReportService:
    def __init__(self, catalog: CatalogService):
        self.catalog = catalog

    def search_products_by_name(self, query: str) -> List[Product]:
        if not isinstance(query, str) or not query.strip():
            raise ValueError("Поисковый запрос не может быть пустым.")
        q = query.strip().lower()
        return [p for p in self.catalog.list_all_products() if q in p.name.lower()]

    def filter_by_category(self, category_id: int) -> List[Product]:
        if category_id not in self.catalog.categories:
            raise KeyError(f"Категория с ID {category_id} не найдена.")
        return [p for p in self.catalog.list_all_products() if p.category_id == category_id]

    def calculate_total_inventory_value(self) -> Decimal:
        total = sum(
            (p.price * Decimal(p.quantity) for p in self.catalog.list_all_products()),
            Decimal("0.00"),
        )
        return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    def export_stock_report_to_csv(self, filepath: str) -> str:
        products = self.catalog.list_all_products()
        with open(filepath, mode="w", newline="", encoding="utf-8-sig") as file:
            writer = csv.writer(file, delimiter=";")
            writer.writerow([
                "ID", "Наименование", "Категория", "Поставщик",
                "Цена", "Остаток", "Мин. порог", "Статус"
            ])
            for p in products:
                cat_name = self.catalog.categories[p.category_id].name
                sup_name = self.catalog.suppliers[p.supplier_id].name
                status = "ДЕФИЦИТ" if p.is_deficit() else "В норме"
                writer.writerow([
                    p.product_id, p.name, cat_name, sup_name,
                    f"{p.price:.2f}", p.quantity, p.min_stock, status
                ])
        return filepath
