from app.models import Category, Supplier, Product
from app.catalog_service import CatalogService
from app.stock_service import StockService
from app.report_service import ReportService


def seed_demo_data(catalog: CatalogService, stock: StockService) -> None:
    catalog.add_category(Category(1, "Комплектующие ПК", "Процессоры, память, накопители"))
    catalog.add_category(Category(2, "Периферия", "Мониторы, клавиатуры, мыши"))

    catalog.add_supplier(Supplier(1, "ООО ТехноОпт", "sales@technoopt.ru", "+7-900-111-22-33"))
    catalog.add_supplier(Supplier(2, "ИП КомпьютерМир", "info@compmir.ru", "+7-900-444-55-66"))

    catalog.add_product(Product(101, "SSD NVMe 1TB", category_id=1, supplier_id=1, price=6500.0, min_stock=10))
    catalog.add_product(Product(102, "Оперативная память DDR4 16GB", category_id=1, supplier_id=1, price=3800.0, min_stock=15))
    catalog.add_product(Product(103, "Механическая клавиатура", category_id=2, supplier_id=2, price=4900.0, min_stock=5))

    # Начальные поступления
    stock.register_incoming(101, 20, "Первичная поставка")
    stock.register_incoming(102, 12, "Первичная поставка")
    stock.register_incoming(103, 5, "Первичная поставка")


def run_demo():
    catalog = CatalogService()
    stock = StockService(catalog)
    reports = ReportService(catalog)

    print("=== 1. Инициализация справочников и начальных остатков ===")
    seed_demo_data(catalog, stock)

    print("\n=== 2. Сценарий 1: Отгрузка товара, пересчёт остатков и защита от ухода в минус ===")
    found = reports.search_products_by_name("SSD")
    ssd = found[0]
    stock.register_outgoing(ssd.product_id, 14, "Заказ клиента #45")
    print(f"После отгрузки остаток '{ssd.name}': {ssd.quantity} шт.")

    # Попытка списать больше, чем есть на складе (состояние не должно испортиться)
    try:
        stock.register_outgoing(ssd.product_id, 10, "Ошибочный заказ")
    except ValueError as e:
        print(f"[Защита сработала]: {e} | Остаток сохранён: {ssd.quantity} шт.")

    # Примеры работы Алгоритма №1 (расчёт остатков по истории)
    print("\n--- Примеры Алгоритма №1 (Сверка остатков по истории) ---")
    for pid in (101, 102, 103):
        print(stock.calculate_stock_from_history(pid))

    print("\n=== 3. Сценарий 2: Выявление дефицита и выгрузка отчёта ===")
    # Списываем всю клавиатуру до 0 для демонстрации критического дефицита
    stock.register_outgoing(103, 5, "Полная отгрузка партии")

    deficit_list = stock.detect_deficit(target_multiplier=1.5)
    print("Выявленный дефицит:")
    for item in deficit_list:
        print(
            f"  [{item['priority']}] {item['product_name']}: "
            f"остаток {item['current_quantity']}/{item['min_stock']}, "
            f"рекомендуется заказать {item['recommended_order']} шт. на сумму {item['estimated_cost']} руб."
        )

    csv_path = reports.export_stock_report_to_csv("stock_report.csv")
    print(f"\nОтчёт успешно выгружен в файл: {csv_path}")
    print(f"Общая стоимость товаров на складе: {reports.calculate_total_inventory_value()} руб.")


if __name__ == "__main__":
    run_demo()
