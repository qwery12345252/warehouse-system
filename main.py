from decimal import Decimal
from app.models import Category, Supplier, Product
from app.catalog_service import CatalogService
from app.stock_service import StockService
from app.report_service import ReportService


def seed_demo_data(catalog: CatalogService, stock: StockService) -> None:
    catalog.add_category(Category(1, "Комплектующие ПК", "Процессоры, память, накопители"))
    catalog.add_category(Category(2, "Периферия", "Мониторы, клавиатуры, мыши"))

    catalog.add_supplier(Supplier(1, "ООО ТехноОпт", "sales@technoopt.ru", "+7-900-111-22-33"))
    catalog.add_supplier(Supplier(2, "ИП КомпьютерМир", "info@compmir.ru", "+7-900-444-55-66"))

    catalog.add_product(Product(101, "SSD NVMe 1TB", category_id=1, supplier_id=1, price=Decimal("6500.00"), min_stock=10))
    catalog.add_product(Product(102, "Оперативная память DDR4 16GB", category_id=1, supplier_id=1, price=Decimal("3800.50"), min_stock=15))
    catalog.add_product(Product(103, "Механическая клавиатура", category_id=2, supplier_id=2, price=Decimal("4900.00"), min_stock=5))

    stock.register_incoming(101, 20, "Первичная поставка")
    stock.register_incoming(102, 12, "Первичная поставка")
    stock.register_incoming(103, 5, "Первичная поставка")


def run_demo():
    catalog = CatalogService()
    stock = StockService(catalog)
    reports = ReportService(catalog)

    print("=== 1. Инициализация справочников и начальных остатков ===")
    seed_demo_data(catalog, stock)

    print("\n=== 2. Сценарий 1: Отгрузка товара, просмотр истории и защита целостности ===")
    ssd = reports.search_products_by_name("SSD")[0]
    stock.register_outgoing(ssd.product_id, 14, "Заказ клиента #45")
    print(f"После отгрузки остаток '{ssd.name}': {ssd.quantity} шт.")

    # Просмотр истории операций по SSD
    ssd_history = stock.get_movements_history(product_id=ssd.product_id)
    print(f"Операций по товару '{ssd.name}': {len(ssd_history)}")
    for mov in ssd_history:
        print(f"  - [{mov.movement_type.upper()}] {mov.amount} шт. ({mov.note})")

    # Проверка защиты от удаления товара с нулевым остатком, если у него есть история
    stock.register_outgoing(103, 5, "Полная отгрузка партии")
    try:
        stock.delete_product_safe(103)
    except RuntimeError as e:
        print(f"[Защита истории]: {e}")

    print("\n--- Примеры Алгоритма №1 (Сверка остатков по истории) ---")
    for pid in (101, 102, 103):
        print(stock.calculate_stock_from_history(pid))

    print("\n=== 3. Сценарий 2: Выявление дефицита и выгрузка отчёта ===")
    deficit_list = stock.detect_deficit(target_multiplier=Decimal("1.5"))
    for item in deficit_list:
        print(
            f"  [{item['priority']}] {item['product_name']}: "
            f"остаток {item['current_quantity']}/{item['min_stock']}, "
            f"рекомендуется заказать {item['recommended_order']} шт. на сумму {item['estimated_cost']} руб."
        )

    csv_path = reports.export_stock_report_to_csv("stock_report.csv")
    print(f"\nОтчёт выгружен: {csv_path}")
    print(f"Общая стоимость товаров на складе: {reports.calculate_total_inventory_value()} руб.")


if __name__ == "__main__":
    run_demo()
