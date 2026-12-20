from decimal import Decimal
import pytest
from app.database import Database
from app.models import Category, Supplier, Product, PermissionDeniedError
from app.notification_service import NotificationService
from app.auth_service import AuthService
from app.catalog_service import CatalogService
from app.stock_service import StockService
from app.report_service import ReportService


@pytest.fixture
def env(tmp_path):
    db_file = str(tmp_path / "test_warehouse.db")
    db = Database(db_file)
    notif = NotificationService(db)
    auth = AuthService(db, notif)
    catalog = CatalogService(db, auth)
    stock = StockService(db, catalog, auth, notif)
    reports = ReportService(db, catalog, auth)

    admin = auth.register_user("admin1", "admin123", "Админ Иван", "admin@test.ru", "admin")
    keeper1 = auth.register_user("keeper1", "keep1234", "Кладовщик Пётр", "k1@test.ru", "storekeeper")
    keeper2 = auth.register_user("keeper2", "keep1234", "Кладовщик Олег", "k2@test.ru", "storekeeper")
    manager = auth.register_user("manager1", "man12345", "Менеджер Анна", "m1@test.ru", "manager")

    auth.login("admin1", "admin123")
    catalog.add_category(Category(1, "Комплектующие"))
    catalog.add_supplier(Supplier(1, "ТехноОпт", "opt@test.ru"))
    catalog.add_product(Product(1, "SSD 1TB", 1, 1, price=Decimal("5000.00"), min_stock=10))
    auth.logout()

    return {
        "db_file": db_file,
        "db": db,
        "notif": notif,
        "auth": auth,
        "catalog": catalog,
        "stock": stock,
        "reports": reports,
        "admin": admin,
        "keeper1": keeper1,
        "keeper2": keeper2,
        "manager": manager,
    }


# 1–3. Авторизация, некорректный вход, заблокированный пользователь
def test_01_login_success_and_password_hashed(env):
    user = env["auth"].login("keeper1", "keep1234")
    assert user.username == "keeper1"
    with env["db"].connect() as conn:
        raw_hash = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user.user_id,)).fetchone()["password_hash"]
    assert "keep1234" not in raw_hash


def test_02_login_invalid_password(env):
    with pytest.raises(ValueError):
        env["auth"].login("keeper1", "wrongpass")


def test_03_blocked_user_cannot_login(env):
    env["auth"].login("admin1", "admin123")
    env["auth"].set_user_active(env["keeper1"].user_id, False)
    env["auth"].logout()

    with pytest.raises(PermissionDeniedError):
        env["auth"].login("keeper1", "keep1234")


# 4–5. Уникальность логина и смена пароля
def test_04_duplicate_username_rejected(env):
    with pytest.raises(ValueError):
        env["auth"].register_user("keeper1", "pass1234", "Дубль", "dup@test.ru", "storekeeper")


def test_05_change_password_and_relogin(env):
    env["auth"].login("keeper1", "keep1234")
    env["auth"].change_password("keep1234", "newpass999")
    env["auth"].logout()

    with pytest.raises(ValueError):
        env["auth"].login("keeper1", "keep1234")
    assert env["auth"].login("keeper1", "newpass999").username == "keeper1"


# 6–8. Разграничение прав по ролям и защита запрещённых действий
def test_06_storekeeper_can_move_stock_but_cannot_change_price(env):
    env["auth"].login("keeper1", "keep1234")
    env["stock"].register_incoming(1, 15)
    assert env["catalog"].get_product(1).quantity == 15

    with pytest.raises(PermissionDeniedError):
        env["catalog"].update_product_price(1, Decimal("6000.00"))


def test_07_manager_can_edit_catalog_but_cannot_move_stock(env):
    env["auth"].login("manager1", "man12345")
    env["catalog"].update_product_price(1, Decimal("5500.00"))
    assert env["catalog"].get_product(1).price == Decimal("5500.00")

    with pytest.raises(PermissionDeniedError):
        env["stock"].register_incoming(1, 5)


def test_08_non_admin_cannot_access_admin_panel(env):
    env["auth"].login("manager1", "man12345")
    with pytest.raises(PermissionDeniedError):
        env["auth"].list_users()


# 9–10. Персонализация данных (чужие операции и чужой профиль/уведомления)
def test_09_storekeeper_sees_only_own_movements(env):
    env["auth"].login("keeper1", "keep1234")
    env["stock"].register_incoming(1, 10, "Приход от первого")
    env["auth"].logout()

    env["auth"].login("keeper2", "keep1234")
    env["stock"].register_incoming(1, 20, "Приход от второго")
    k2_history = env["stock"].get_movements_history()
    assert len(k2_history) == 1
    assert k2_history[0].amount == 20
    env["auth"].logout()

    env["auth"].login("manager1", "man12345")
    assert len(env["stock"].get_movements_history()) == 2


def test_10_cannot_edit_other_user_profile_or_read_notifications(env):
    env["auth"].login("keeper1", "keep1234")
    with pytest.raises(PermissionDeniedError):
        env["auth"].update_profile(env["keeper2"].user_id, "Взлом", "hack@test.ru")
    with pytest.raises(PermissionDeniedError):
        env["notif"].get_user_notifications(env["keeper1"], env["keeper2"].user_id)


# 11–12. Админ-панель: смена роли и защита последнего администратора
def test_11_admin_changes_role_and_notifies_user(env):
    env["auth"].login("admin1", "admin123")
    updated = env["auth"].change_user_role(env["keeper1"].user_id, "manager")
    assert updated.role == "manager"
    env["auth"].logout()

    k1 = env["auth"].login("keeper1", "keep1234")
    assert env["notif"].get_unread_count(k1) >= 2  # WELCOME + ROLE_CHANGED


def test_12_cannot_block_or_demote_last_active_admin(env):
    env["auth"].login("admin1", "admin123")
    with pytest.raises(RuntimeError):
        env["auth"].set_user_active(env["admin"].user_id, False)
    with pytest.raises(RuntimeError):
        env["auth"].change_user_role(env["admin"].user_id, "manager")


# 13–14. Уведомления о дефиците и массовая отметка о прочтении
def test_13_low_stock_triggers_manager_notification(env):
    env["auth"].login("keeper1", "keep1234")
    env["stock"].register_incoming(1, 12)
    env["stock"].register_outgoing(1, 5)  # Остаток 7 < min_stock 10
    env["auth"].logout()

    man = env["auth"].login("manager1", "man12345")
    notes = env["notif"].get_user_notifications(man, man.user_id, only_unread=True)
    assert any(n.event_type == "LOW_STOCK" for n in notes)


def test_14_mark_all_notifications_read(env):
    man = env["auth"].login("manager1", "man12345")
    env["notif"].create_notification(man.user_id, "INFO", "Тест 1")
    env["notif"].create_notification(man.user_id, "INFO", "Тест 2")
    assert env["notif"].get_unread_count(man) >= 2

    env["notif"].mark_all_as_read(man)
    assert env["notif"].get_unread_count(man) == 0


# 15–16. Сохранение данных после перезапуска приложения и журналы аудита
def test_15_persistence_after_app_restart(env):
    env["auth"].login("keeper1", "keep1234")
    env["stock"].register_incoming(1, 25)
    env["auth"].logout()

    # Имитируем перезапуск приложения: создаём новые экземпляры сервисов поверх того же файла БД
    restarted_db = Database(env["db_file"])
    restarted_notif = NotificationService(restarted_db)
    restarted_auth = AuthService(restarted_db, restarted_notif)
    restarted_catalog = CatalogService(restarted_db, restarted_auth)

    restarted_auth.login("manager1", "man12345")
    assert restarted_catalog.get_product(1).quantity == 25


def test_16_admin_audit_logs_and_stats(env):
    env["auth"].login("admin1", "admin123")
    stats = env["auth"].get_users_statistics()
    assert stats["total_users"] == 4
    assert stats["admins"] == 1
    logs = env["auth"].get_user_audit_logs(env["admin"].user_id)
    assert len(logs) >= 1
