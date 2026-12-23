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


def test_11_admin_changes_role_and_notifies_user(env):
    env["auth"].login("admin1", "admin123")
    updated = env["auth"].change_user_role(env["keeper1"].user_id, "manager")
    assert updated.role == "manager"
    env["auth"].logout()

    k1 = env["auth"].login("keeper1", "keep1234")
    assert env["notif"].get_unread_count(k1) >= 2


def test_12_cannot_block_or_demote_last_active_admin(env):
    env["auth"].login("admin1", "admin123")
    with pytest.raises(RuntimeError):
        env["auth"].set_user_active(env["admin"].user_id, False)
    with pytest.raises(RuntimeError):
        env["auth"].change_user_role(env["admin"].user_id, "manager")


def test_13_low_stock_triggers_manager_notification(env):
    env["auth"].login("keeper1", "keep1234")
    env["stock"].register_incoming(1, 12)
    env["stock"].register_outgoing(1, 5)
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


def test_15_persistence_after_app_restart(env):
    env["auth"].login("keeper1", "keep1234")
    env["stock"].register_incoming(1, 25)
    env["auth"].logout()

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


def test_17_update_product_full_and_invalid_relation(env):
    env["auth"].login("manager1", "man12345")
    updated = env["catalog"].update_product(1, "Монитор 27 IPS", 1, 1, Decimal("22500.00"), min_stock=4)
    assert updated.name == "Монитор 27 IPS"
    assert updated.price == Decimal("22500.00")
    assert updated.min_stock == 4

    with pytest.raises(KeyError):
        env["catalog"].update_product(1, "Монитор 27 IPS", 999, 1, Decimal("22500.00"), min_stock=4)


def test_18_reproduce_bug_edit_product_empty_name_or_negative_min_stock(env):
    env["auth"].login("admin1", "admin123")
    with pytest.raises(ValueError):
        env["catalog"].update_product(1, "   ", 1, 1, Decimal("5000.00"), min_stock=5)
    with pytest.raises(ValueError):
        env["catalog"].update_product(1, "SSD 1TB", 1, 1, Decimal("5000.00"), min_stock=-3)


def test_19_end_to_end_scenario_create_receive_ship_and_analytics(env):
    from app.analytics_service import AnalyticsService
    analytics = AnalyticsService(env["db"], env["auth"])

    env["auth"].login("manager1", "man12345")
    env["catalog"].add_product(Product(50, "Процессор Ryzen 5", 1, 1, Decimal("12000.00"), min_stock=5))
    env["auth"].logout()

    env["auth"].login("keeper1", "keep1234")
    env["stock"].register_incoming(50, 10, "Новая партия")
    env["stock"].register_outgoing(50, 7, "Продажа клиенту")
    env["auth"].logout()

    env["auth"].login("manager1", "man12345")
    summary = analytics.get_analytics_summary()
    assert summary["period_incoming_qty"] == 10
    assert summary["period_outgoing_qty"] == 7
    assert env["catalog"].get_product(50).quantity == 3


def test_20_web_app_login_and_catalog_render(env, monkeypatch):
    import web_app
    monkeypatch.setattr(web_app, "DB_PATH", env["db_file"])
    client = web_app.app.test_client()

    resp = client.post("/login", data={"username": "admin1", "password": "admin123"}, follow_redirects=True)
    assert resp.status_code == 200
    assert "SSD 1TB" in resp.get_data(as_text=True)


def test_21_import_valid_csv_success(env):
    from app.import_service import ImportService
    importer = ImportService(env["db"], env["catalog"], env["auth"])
    env["auth"].login("manager1", "man12345")

    csv_bytes = "product_id;name;category_id;supplier_id;price;min_stock\n301;Кулер DeepCool;1;1;2500.00;5\n".encode("utf-8")
    preview = importer.preview_import("valid.csv", csv_bytes)
    assert preview["valid_count"] == 1
    assert preview["error_count"] == 0

    res = importer.execute_import(preview)
    assert res["imported_count"] == 1
    assert env["catalog"].get_product(301).name == "Кулер DeepCool"


def test_22_import_invalid_format_rejected(env):
    from app.import_service import ImportService
    importer = ImportService(env["db"], env["catalog"], env["auth"])
    env["auth"].login("manager1", "man12345")

    with pytest.raises(ValueError, match="Неподдерживаемый формат"):
        importer.preview_import("data.txt", b"1;2;3")


def test_23_import_missing_required_fields(env):
    from app.import_service import ImportService
    importer = ImportService(env["db"], env["catalog"], env["auth"])
    env["auth"].login("manager1", "man12345")

    bad_csv = "product_id;name;price\n302;Блок питания;4000.00\n".encode("utf-8")
    with pytest.raises(ValueError, match="отсутствуют обязательные столбцы"):
        importer.preview_import("missing.csv", bad_csv)


def test_24_import_duplicate_file_rejected(env):
    from app.import_service import ImportService
    importer = ImportService(env["db"], env["catalog"], env["auth"])
    env["auth"].login("manager1", "man12345")

    csv_bytes = "product_id;name;category_id;supplier_id;price;min_stock\n303;Корпус ATX;1;1;4900.00;3\n".encode("utf-8")
    importer.execute_import(importer.preview_import("once.csv", csv_bytes))

    second_preview = importer.preview_import("once.csv", csv_bytes)
    assert second_preview["valid_count"] == 0
    assert second_preview["error_count"] == 1
    assert "Дубликат" in second_preview["errors"][0]["reason"]


def test_25_import_business_rule_violation_negative_price_and_nonzero_qty(env):
    from app.import_service import ImportService
    importer = ImportService(env["db"], env["catalog"], env["auth"])
    env["auth"].login("manager1", "man12345")

    bad_json = b'[{"product_id": 304, "name": "Test", "category_id": 1, "supplier_id": 1, "price": "-100", "min_stock": 2, "quantity": 10}]'
    preview = importer.preview_import("bad.json", bad_json)
    assert preview["valid_count"] == 0
    assert preview["error_count"] == 1


def test_26_bulk_incoming_success(env):
    from app.bulk_service import BulkService
    bulk = BulkService(env["db"], env["catalog"], env["stock"], env["auth"])
    env["auth"].login("manager1", "man12345")
    env["catalog"].add_product(Product(2, "NVMe 2TB", 1, 1, Decimal("9000.00"), 5))
    env["auth"].logout()

    env["auth"].login("keeper1", "keep1234")
    res = bulk.bulk_incoming([1, 2], amount=10)
    assert len(res["succeeded"]) == 2
    assert env["catalog"].get_product(1).quantity == 10
    assert env["catalog"].get_product(2).quantity == 10


def test_27_bulk_operation_invalid_data(env):
    from app.bulk_service import BulkService
    bulk = BulkService(env["db"], env["catalog"], env["stock"], env["auth"])
    env["auth"].login("keeper1", "keep1234")

    with pytest.raises(ValueError):
        bulk.bulk_incoming([], amount=5)
    with pytest.raises(ValueError):
        bulk.bulk_incoming([1], amount=-5)


def test_28_bulk_operation_permission_denied(env):
    from app.bulk_service import BulkService
    bulk = BulkService(env["db"], env["catalog"], env["stock"], env["auth"])
    env["auth"].login("keeper1", "keep1234")

    with pytest.raises(PermissionDeniedError):
        bulk.bulk_change_category([1], new_category_id=1)


def test_29_backup_creation_and_listing(env, tmp_path):
    from app.backup_service import BackupService
    backups = BackupService(env["db"], env["auth"], backup_dir=str(tmp_path / "bkp"))
    env["auth"].login("admin1", "admin123")

    created = backups.create_backup()
    assert created["size_bytes"] > 0
    listing = backups.list_backups()
    assert len(listing) == 1
    assert listing[0]["filename"] == created["filename"]


def test_30_backup_restore_and_pre_restore_safety_copy(env, tmp_path):
    from app.backup_service import BackupService
    backups = BackupService(env["db"], env["auth"], backup_dir=str(tmp_path / "bkp"))

    env["auth"].login("admin1", "admin123")
    env["stock"].register_incoming(1, 10)
    bkp = backups.create_backup()

    env["stock"].register_incoming(1, 40)
    assert env["catalog"].get_product(1).quantity == 50

    res = backups.restore_backup(bkp["filename"])
    assert res["safety_backup"].startswith("pre_restore_")
    assert env["catalog"].get_product(1).quantity == 10


def test_31_archive_product_success_and_saves_date(env):
    env["auth"].login("manager1", "man12345")
    archived = env["catalog"].archive_product(1, reason="Устаревшая модель")
    assert archived.is_archived is True
    assert archived.archived_at is not None
    assert env["catalog"].list_all_products() == []
    assert len(env["catalog"].list_archived_products()) == 1


def test_32_restore_product_from_archive_success(env):
    env["auth"].login("manager1", "man12345")
    env["catalog"].archive_product(1)
    restored = env["catalog"].restore_product(1)
    assert restored.is_archived is False
    assert restored.archived_at is None
    assert len(env["catalog"].list_all_products()) == 1


def test_33_cannot_archive_product_with_positive_stock(env):
    env["auth"].login("keeper1", "keep1234")
    env["stock"].register_incoming(1, 5)
    env["auth"].logout()

    env["auth"].login("manager1", "man12345")
    with pytest.raises(RuntimeError, match="остаток"):
        env["catalog"].archive_product(1)


def test_34_cannot_archive_already_archived_product(env):
    env["auth"].login("manager1", "man12345")
    env["catalog"].archive_product(1)
    with pytest.raises(RuntimeError, match="уже находится в архиве"):
        env["catalog"].archive_product(1)


def test_35_restore_conflict_when_active_duplicate_name_exists(env):
    env["auth"].login("manager1", "man12345")
    env["catalog"].archive_product(1)
    env["catalog"].add_product(Product(2, "SSD 1TB", 1, 1, Decimal("5500.00"), 5))

    with pytest.raises(RuntimeError, match="Конфликт при восстановлении"):
        env["catalog"].restore_product(1)


def test_36_archived_state_persists_after_restart(env):
    env["auth"].login("manager1", "man12345")
    archived = env["catalog"].archive_product(1)
    saved_date = archived.archived_at
    env["auth"].logout()

    db2 = Database(env["db_file"])
    auth2 = AuthService(db2, NotificationService(db2))
    cat2 = CatalogService(db2, auth2)
    auth2.login("manager1", "man12345")

    reloaded = cat2.get_product_any(1)
    assert reloaded.is_archived is True
    assert reloaded.archived_at == saved_date


def test_37_archived_product_blocks_new_operations_but_preserves_history(env):
    env["auth"].login("keeper1", "keep1234")
    env["stock"].register_incoming(1, 8, "Приход до архивации")
    env["stock"].register_outgoing(1, 8, "Списание до архивации")
    env["auth"].logout()

    env["auth"].login("manager1", "man12345")
    env["catalog"].archive_product(1)
    env["auth"].logout()

    env["auth"].login("keeper1", "keep1234")
    with pytest.raises(KeyError):
        env["stock"].register_incoming(1, 5)
    assert len(env["stock"].get_movements_history(product_id=1)) == 2


def test_38_storekeeper_cannot_archive_or_restore(env):
    env["auth"].login("keeper1", "keep1234")
    with pytest.raises(PermissionDeniedError):
        env["catalog"].archive_product(1)
