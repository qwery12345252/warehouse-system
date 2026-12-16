from decimal import Decimal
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
    catalog.add_product(Product(1, "Монитор 24", 1, 1, price=Decimal("15000.00"), min_stock=5))
    return catalog, stock, reports


# --- КОРРЕКТНЫЕ СЦЕНАРИИ ---
def test_valid_incoming_and_outgoing(setup_warehouse):
    catalog, stock, _ = setup_warehouse
    stock.register_incoming(1, 10)
    stock.register_outgoing(1, 4)
    assert catalog.get_product(1).quantity == 6


def test_valid_history_filter_and_calculation(setup_warehouse):
    _, stock, _ = setup_warehouse
    stock.register_incoming(1, 12, "Приход 1")
    stock.register_outgoing(1, 5, "Расход 1")
    assert len(stock.get_movements_history(product_id=1, movement_type="in")) == 1
    res = stock.calculate_stock_from_history(1)
    assert res["calculated_balance"] == 7
    assert res["is_consistent"] is True


def test_valid_deficit_detection_decimal(setup_warehouse):
    _, stock, _ = setup_warehouse
    stock.register_incoming(1, 2)
    deficit = stock.detect_deficit(target_multiplier=Decimal("2.0"))
    assert len(deficit) == 1
    assert deficit[0]["shortage"] == 3
    assert deficit[0]["recommended_order"] == 8
    assert deficit[0]["estimated_cost"] == Decimal("120000.00")


def test_valid_search_and_total_value(setup_warehouse):
    _, stock, reports = setup_warehouse
    stock.register_incoming(1, 3)
    assert len(reports.search_products_by_name("монитор")) == 1
    assert reports.calculate_total_inventory_value() == Decimal("45000.00")


# --- НЕКОРРЕКТНЫЕ СЦЕНАРИИ ---
def test_invalid_nonzero_initial_quantity():
    with pytest.raises(ValueError):
        Product(2, "Мышь", 1, 1, price=Decimal("500.00"), min_stock=2, quantity=5)


def test_invalid_float_amount_or_price(setup_warehouse):
    _, stock, _ = setup_warehouse
    with pytest.raises(TypeError):
        Product(2, "Мышь", 1, 1, price=500.50, min_stock=2)
    with pytest.raises(TypeError):
        stock.register_incoming(1, 2.5)


def test_invalid_delete_product_with_history_or_reuse_id(setup_warehouse):
    catalog, stock, _ = setup_warehouse
    stock.register_incoming(1, 5)
    stock.register_outgoing(1, 5)
    # Остаток 0, но история есть — удаление запрещено
    with pytest.raises(RuntimeError):
        stock.delete_product_safe(1)

    # Товар без истории можно удалить, но повторно занять его ID нельзя
    catalog.add_product(Product(2, "Кабель", 1, 1, price=Decimal("300.00"), min_stock=1))
    stock.delete_product_safe(2)
    with pytest.raises(ValueError):
        catalog.add_product(Product(2, "Другой кабель", 1, 1, price=Decimal("400.00"), min_stock=1))


# --- ГРАНИЧНЫЕ ЗНАЧЕНИЯ ---
def test_boundary_exact_min_stock_no_deficit(setup_warehouse):
    _, stock, _ = setup_warehouse
    stock.register_incoming(1, 5)
    assert stock.detect_deficit() == []


def test_boundary_zero_stock_critical_priority(setup_warehouse):
    _, stock, _ = setup_warehouse
    deficit = stock.detect_deficit()
    assert deficit[0]["priority"] == "КРИТИЧЕСКИЙ"


def test_boundary_empty_catalog_deficit():
    catalog = CatalogService()
    stock = StockService(catalog)
    assert stock.detect_deficit() == []
