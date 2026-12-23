import os
from decimal import Decimal
from app.database import Database
from app.models import Category, Supplier, Product
from app.notification_service import NotificationService
from app.auth_service import AuthService
from app.catalog_service import CatalogService
from app.stock_service import StockService

def populate_database(db_path: str = "warehouse.db", reset: bool = False):
    if reset and os.path.exists(db_path):
        os.remove(db_path)

    db = Database(db_path)

    notif = NotificationService(db)
    auth = AuthService(db, notif)
    catalog = CatalogService(db, auth)
    stock = StockService(db, catalog, auth, notif)

    # Пользователи
    auth.register_user("admin", "admin123", "Иванов Андрей (Админ)", "admin@warehouse.ru", "admin")
    auth.register_user("keeper", "keep1234", "Петров Сергей (Кладовщик)", "keeper@warehouse.ru", "storekeeper")
    auth.register_user("manager", "man12345", "Смирнова Анна (Менеджер)", "manager@warehouse.ru", "manager")

    auth.login("admin", "admin123")

    categories = [
        Category(1, "Накопители SSD/HDD", "Твердотельные и жёсткие диски"),
        Category(2, "Оперативная память", "Модули DDR4 и DDR5"),
        Category(3, "Процессоры", "CPU Intel и AMD"),
        Category(4, "Периферия", "Клавиатуры, мыши, гарнитуры"),
        Category(5, "Сетевое оборудование", "Роутеры, коммутаторы, кабели"),
    ]
    for c in categories:
        catalog.add_category(c)

    suppliers = [
        Supplier(1, "ООО ТехноОпт", "sales@technoopt.ru", "+7-900-111-11-11"),
        Supplier(2, "АО СитиДистрибьюшн", "b2b@citydist.ru", "+7-900-222-22-22"),
        Supplier(3, "ИП КомпьютерМир", "info@compmir.ru", "+7-900-333-33-33"),
        Supplier(4, "ООО НетворкПро", "order@netpro.ru", "+7-900-444-44-44"),
    ]
    for s in suppliers:
        catalog.add_supplier(s)

    # 32 товара для проверки поиска, фильтров, сортировки и аналитики
    products_data = [
        (101, "SSD Samsung 980 1TB", 1, 1, "7900.00", 10, 25, 18),
        (102, "SSD Kingston NV2 500GB", 1, 1, "3800.00", 15, 30, 12),
        (103, "SSD WD Blue 2TB", 1, 2, "12500.00", 8, 8, 5),
        (104, "HDD Seagate Barracuda 2TB", 1, 2, "5400.00", 10, 14, 4),
        (105, "HDD Toshiba P300 1TB", 1, 3, "4100.00", 10, 10, 10),
        (106, "SSD Crucial MX500 1TB", 1, 1, "6900.00", 12, 20, 6),
        (107, "RAM Kingston Fury 16GB DDR4", 2, 1, "3900.00", 20, 40, 25),
        (108, "RAM Corsair Vengeance 32GB DDR5", 2, 2, "11200.00", 10, 15, 4),
        (109, "RAM Samsung 8GB DDR4", 2, 3, "2100.00", 25, 50, 20),
        (110, "RAM G.Skill Ripjaws 16GB DDR4", 2, 1, "4200.00", 15, 18, 9),
        (111, "RAM Patriot Viper 32GB DDR4", 2, 2, "7400.00", 10, 12, 2),
        (112, "RAM Crucial 16GB DDR5", 2, 3, "5600.00", 12, 14, 14),
        (113, "CPU Intel Core i5-12400F", 3, 2, "13900.00", 8, 20, 14),
        (114, "CPU Intel Core i7-13700K", 3, 2, "36500.00", 5, 7, 3),
        (115, "CPU AMD Ryzen 5 5600", 3, 1, "11800.00", 10, 25, 19),
        (116, "CPU AMD Ryzen 7 7700X", 3, 1, "28900.00", 6, 9, 4),
        (117, "CPU Intel Core i3-12100F", 3, 3, "8400.00", 10, 15, 5),
        (118, "CPU AMD Ryzen 9 7900X", 3, 2, "41000.00", 4, 4, 1),
        (119, "Клавиатура Logitech K120", 4, 3, "1200.00", 30, 60, 25),
        (120, "Мышь Logitech G102", 4, 3, "2300.00", 25, 45, 30),
        (121, "Клавиатура Keychron K2", 4, 1, "8900.00", 8, 12, 5),
        (122, "Гарнитура HyperX Cloud II", 4, 2, "7600.00", 10, 14, 6),
        (123, "Мышь Razer DeathAdder", 4, 1, "4500.00", 15, 16, 16),
        (124, "Веб-камера Logitech C920", 4, 2, "6800.00", 10, 12, 3),
        (125, "Роутер Keenetic Giga", 5, 4, "11900.00", 8, 18, 11),
        (126, "Роутер TP-Link Archer AX55", 5, 4, "6400.00", 12, 22, 8),
        (127, "Коммутатор D-Link 8 портов", 5, 4, "1900.00", 15, 25, 9),
        (128, "Коммутатор TP-Link 16 портов", 5, 4, "4800.00", 10, 12, 7),
        (129, "Патч-корд Cat6 3м (упак. 10шт)", 5, 3, "1500.00", 20, 35, 10),
        (130, "Точка доступа Ubiquiti UniFi", 5, 4, "14200.00", 6, 8, 5),
        (131, "Роутер MikroTik hAP ax2", 5, 4, "10500.00", 8, 10, 2),
        (132, "Адаптер Wi-Fi USB TP-Link", 5, 3, "1100.00", 20, 24, 12),
    ]

    for pid, name, cat_id, sup_id, price, min_st, qty_in, qty_out in products_data:
        catalog.add_product(Product(pid, name, cat_id, sup_id, Decimal(price), min_st))
        if qty_in > 0:
            stock.register_incoming(pid, qty_in, "Плановая поставка")
        if qty_out > 0:
            stock.register_outgoing(pid, qty_out, "Отгрузка по заказам")

    # Демонстрационное изменение цены для фиксации old_value -> new_value в журнале действий
    catalog.update_product_price(101, Decimal("8200.00"))
    auth.logout()
    print("База данных успешно заполнена 32 товарами и историей операций!")

if __name__ == "__main__":
    populate_database()
