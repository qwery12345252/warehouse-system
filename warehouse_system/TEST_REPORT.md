# Отчёт о тестировании (TEST_REPORT)

Тестирование выполнено с помощью фреймворка `pytest` (`pytest -v`).

| № | Категория | Название теста | Входные данные | Ожидаемый результат | Статус |
|---|-----------|----------------|----------------|---------------------|--------|
| 1 | Корректные | `test_valid_incoming_and_outgoing` | Приход 10, расход 4 | Остаток = 6 | PASSED |
| 2 | Корректные | `test_valid_history_calculation` | Приход 12, расход 5 | `calculated_balance == 7`, `is_consistent == True` | PASSED |
| 3 | Корректные | `test_valid_deficit_detection` | Остаток 2, `min_stock=5`, `mult=2.0` | Дефицит 3, к заказу 8 | PASSED |
| 4 | Корректные | `test_valid_search_and_total_value` | Поиск `"монитор"`, остаток 3 по 15000 | Найден 1 товар, сумма 45000.0 | PASSED |
| 5 | Некорректные | `test_invalid_negative_price` | `price = -500.0` | Исключение `ValueError` | PASSED |
| 6 | Некорректные | `test_invalid_outgoing_exceeds_stock` | Остаток 3, списание 5 | `ValueError`, остаток остаётся 3 | PASSED |
| 7 | Некорректные | `test_invalid_missing_product` | `product_id = 999` | Исключение `KeyError` | PASSED |
| 8 | Граничные | `test_boundary_exact_min_stock_no_deficit` | Остаток = 5, `min_stock = 5` | Список дефицита пуст (`[]`) | PASSED |
| 9 | Граничные | `test_boundary_zero_stock_critical_priority` | Остаток = 0, `min_stock = 5` | Приоритет `"КРИТИЧЕСКИЙ"` | PASSED |
| 10 | Граничные | `test_boundary_empty_catalog_deficit` | Пустой каталог товаров | Возврат пустого списка (`[]`) | PASSED |
