import csv
from typing import Any, Dict, List
from app.database import Database
from app.models import PermissionDeniedError
from app.catalog_service import CatalogService
from app.auth_service import AuthService

class ReportService:
    def __init__(self, db: Database, catalog: CatalogService, auth: AuthService):
        self.db = db
        self.catalog = catalog
        self.auth = auth

    def _require_exporter(self):
        user = self.auth._require_auth()
        if user.role not in ("admin", "manager"):
            raise PermissionDeniedError("Экспорт отчётов доступен только администратору и менеджеру.")
        return user

    def export_products_list_csv(self, items: List[Dict[str, Any]], filepath: str, report_label: str = "Каталог") -> str:
        user = self._require_exporter()
        try:
            with open(filepath, mode="w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f, delimiter=";")
                writer.writerow([
                    "ID товара", "Наименование", "Категория", "Поставщик",
                    "Цена (руб.)", "Текущий остаток", "Мин. порог", "Общая стоимость (руб.)", "Статус"
                ])
                for item in items:
                    writer.writerow([
                        item["id"],
                        item["name"],
                        item["category_name"],
                        item["supplier_name"],
                        f"{item['price']:.2f}",
                        item["quantity"],
                        item["min_stock"],
                        f"{item['total_value']:.2f}",
                        item["status"],
                    ])
        except OSError as e:
            self.auth.log_action(user.user_id, "EXPORT_CSV", f"Ошибка записи {filepath}: {e}", "Report", filepath, "ERROR")
            raise RuntimeError(f"Не удалось сохранить файл '{filepath}': {e}")

        self.auth.log_action(
            user.user_id, "EXPORT_CSV", f"Выгружен отчёт '{report_label}' ({len(items)} строк)", "Report", filepath, "SUCCESS"
        )
        return filepath

    def export_analytics_csv(self, summary: Dict[str, Any], filepath: str) -> str:
        user = self._require_exporter()
        try:
            with open(filepath, mode="w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f, delimiter=";")
                writer.writerow(["Полный аналитический отчёт склада за период", summary["period"]])
                writer.writerow(["Показатель", "Значение"])
                writer.writerow(["Всего активных позиций (SKU)", summary["total_sku"]])
                writer.writerow(["Позиций в архиве", summary.get("archived_count", 0)])
                writer.writerow(["Общая стоимость запасов (руб.)", f"{summary['total_inventory_value']:.2f}"])
                writer.writerow(["Позиций в дефиците", summary["deficit_count"]])
                writer.writerow(["Поступления за период (шт.)", summary["period_incoming_qty"]])
                writer.writerow(["Списания за период (шт.)", summary["period_outgoing_qty"]])
                writer.writerow(["Средняя цена товара (руб.)", f"{summary['average_price']:.2f}"])
                writer.writerow(["Самый востребованный товар", summary["top_demanded_product"]])
                writer.writerow([])
                writer.writerow(["Группировка по категориям"])
                writer.writerow(["Категория", "Количество товаров", "Суммарный остаток (шт.)", "Стоимость запасов (руб.)"])
                for cat in summary["categories"]:
                    writer.writerow([
                        cat["category"],
                        cat["sku_count"],
                        cat["total_qty"],
                        f"{cat['total_value']:.2f}",
                    ])
                writer.writerow([])
                writer.writerow(["Полная статистика движения по всем товарам за период"])
                writer.writerow(["ID", "Наименование", "Категория", "Поступило (шт.)", "Списано (шт.)", "Текущий остаток (шт.)", "Стоимость остатка (руб.)"])
                for p in summary.get("all_products_analytics", []):
                    writer.writerow([
                        p["product_id"],
                        p["product_name"],
                        p["category_name"],
                        p["in_qty"],
                        p["out_qty"],
                        p["current_qty"],
                        f"{p['total_value']:.2f}",
                    ])
        except OSError as e:
            raise RuntimeError(f"Ошибка формирования аналитического отчёта '{filepath}': {e}")

        self.auth.log_action(
            user.user_id, "EXPORT_ANALYTICS", f"Выгружен полный аналитический отчёт за {summary['period']}", "Report", filepath, "SUCCESS"
        )
        return filepath