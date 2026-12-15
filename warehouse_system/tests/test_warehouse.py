import pytest
from app.models import Category, Supplier, Product
from app.catalog_service import CatalogService
from app.stock_service import StockService
from app.report_service import ReportService


@pytest.fixture
def setup_warehouse():
    catalog = CatalogService()
    stock = StockService(catalog)
    reports = ReportService(catalog)

    catalog.add_category(Category(1, "Электроника"))
    catalog.add_supplier(Supplier(1, "Поставщик А", "a@test.ru"))
    catalog.add_product(Product(1, "Монитор 24", 1, 1, price=15000.0, min_stock=5))
    return catalog, stock, reports


# --- 4 СЦЕНАРИЯ С КОРРЕКТНЫМИ ДАННЫМИ ---
def test_valid_incoming_and_outgoing(setup_warehouse):
    catalog, stock, _ = setup_warehouse
    stock.register_incoming(1, 10)
    stock.register_outgoing(1, 4)
    assert catalog.get_product(1).quantity == 6


def test_valid_history_calculation(setup_warehouse):
    _, stock, _ = setup_warehouse
    stock.register_incoming(1, 12)
    stock.register_outgoing(1, 5)
    res = stock.calculate_stock_from_history(1)
    assert res["calculated_balance"] == 7
    assert res["is_consistent"] is True


def test_valid_deficit_detection(setup_warehouse):
    _, stock, _ = setup_warehouse
    stock.register_incoming(1, 2)  # min_stock = 5 -> дефицит 3 шт.
    deficit = stock.detect_deficit(target_multiplier=2.0)
    assert len(deficit) == 1
    assert deficit[0]["shortage"] == 3
    assert deficit[0]["recommended_order"] == 8  # (5 * 2.0) - 2 = 8


def test_valid_search_and_total_value(setup_warehouse):
    _, stock, reports = setup_warehouse
    stock.register_incoming(1, 3)
    assert len(reports.search_products_by_name("монитор")) == 1
    assert reports.calculate_total_inventory_value() == 45000.0


# --- 3 СЦЕНАРИЯ С НЕКОРРЕКТНЫМИ ДАННЫМИ ---
def test_invalid_negative_price():
    with pytest.raises(ValueError):
        Product(2, "Мышь", 1, 1, price=-500.0, min_stock=2)


def test_invalid_outgoing_exceeds_stock(setup_warehouse):
    catalog, stock, _ = setup_warehouse
    stock.register_incoming(1, 3)
    with pytest.raises(ValueError):
        stock.register_outgoing(1, 5)
    assert catalog.get_product(1).quantity == 3  # Состояние не повреждено


def test_invalid_missing_product(setup_warehouse):
    _, stock, _ = setup_warehouse
    with pytest.raises(KeyError):
        stock.register_incoming(999, 10)


# --- 3 СЦЕНАРИЯ С ГРАНИЧНЫМИ ЗНАЧЕНИЯМИ ---
def test_boundary_exact_min_stock_no_deficit(setup_warehouse):
    _, stock, _ = setup_warehouse
    stock.register_incoming(1, 5)  # Ровно min_stock = 5
    assert stock.detect_deficit() == []


def test_boundary_zero_stock_critical_priority(setup_warehouse):
    _, stock, _ = setup_warehouse
    # Остаток 0 при min_stock = 5
    deficit = stock.detect_deficit()
    assert deficit[0]["priority"] == "КРИТИЧЕСКИЙ"


def test_boundary_empty_catalog_deficit():
    catalog = CatalogService()
    stock = StockService(catalog)
    assert stock.detect_deficit() == []
