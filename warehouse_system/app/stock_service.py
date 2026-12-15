from typing import Dict, List
from app.models import StockMovement
from app.catalog_service import CatalogService


class StockService:
    def __init__(self, catalog: CatalogService):
        self.catalog = catalog
        self.movements: List[StockMovement] = []
        self._next_movement_id = 1

    def register_incoming(self, product_id: int, amount: int, note: str = "") -> StockMovement:
        """Оформление поступления товара на склад."""
        product = self.catalog.get_product(product_id)
        product.increase_stock(amount)
        movement = StockMovement(
            movement_id=self._next_movement_id,
            product_id=product_id,
            movement_type="in",
            amount=amount,
            note=note,
        )
        self._next_movement_id += 1
        self.movements.append(movement)
        return movement

    def register_outgoing(self, product_id: int, amount: int, note: str = "") -> StockMovement:
        """Оформление списания/отгрузки товара со склада."""
        product = self.catalog.get_product(product_id)
        product.decrease_stock(amount)
        movement = StockMovement(
            movement_id=self._next_movement_id,
            product_id=product_id,
            movement_type="out",
            amount=amount,
            note=note,
        )
        self._next_movement_id += 1
        self.movements.append(movement)
        return movement

    # --- КЛЮЧЕВОЙ АЛГОРИТМ №1: Расчёт остатков по журналу операций ---
    def calculate_stock_from_history(self, product_id: int) -> Dict[str, int | bool]:
        """
        Пересчитывает остаток товара на основе всей истории поступлений и списаний,
        сверяет его с текущим остатком в карточке товара.
        """
        product = self.catalog.get_product(product_id)
        total_in = 0
        total_out = 0

        for mov in self.movements:
            if mov.product_id == product_id:
                if mov.movement_type == "in":
                    total_in += mov.amount
                elif mov.movement_type == "out":
                    total_out += mov.amount

        calculated_balance = total_in - total_out
        if calculated_balance < 0:
            raise RuntimeError(f"Нарушение целостности журнала для товара ID {product_id}: отрицательный расчётный остаток.")

        return {
            "product_id": product_id,
            "total_in": total_in,
            "total_out": total_out,
            "calculated_balance": calculated_balance,
            "actual_balance": product.quantity,
            "is_consistent": calculated_balance == product.quantity,
        }

    # --- КЛЮЧЕВОЙ АЛГОРИТМ №2: Выявление дефицита и расчёт потребности к закупке ---
    def detect_deficit(self, target_multiplier: float = 1.5) -> List[dict]:
        """
        Анализирует товары на складе и выявляет позиции с дефицитом (quantity < min_stock).
        Рассчитывает рекомендуемый объём заказа до целевого уровня (min_stock * target_multiplier)
        и сортирует по критичности (от нулевых остатков к частичному дефициту).
        """
        if target_multiplier < 1.0:
            raise ValueError("Коэффициент целевого запаса не может быть меньше 1.0.")

        products = self.catalog.list_all_products()
        if not products:
            return []

        deficit_items = []
        for product in products:
            if product.is_deficit():
                shortage = product.min_stock - product.quantity
                target_stock = int(round(product.min_stock * target_multiplier))
                recommended_order = max(shortage, target_stock - product.quantity)
                estimated_cost = round(recommended_order * product.price, 2)

                priority = "КРИТИЧЕСКИЙ" if product.quantity == 0 else "ВЫСОКИЙ"

                deficit_items.append({
                    "product_id": product.product_id,
                    "product_name": product.name,
                    "supplier_id": product.supplier_id,
                    "current_quantity": product.quantity,
                    "min_stock": product.min_stock,
                    "shortage": shortage,
                    "recommended_order": recommended_order,
                    "estimated_cost": estimated_cost,
                    "priority": priority,
                })

        # Сортировка: сначала критические (0 на складе), затем по убыванию нехватки
        deficit_items.sort(key=lambda item: (item["current_quantity"] > 0, -item["shortage"]))
        return deficit_items
