from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Literal, Optional
from app.database import Database
from app.models import StockMovement, validate_strict_int, PermissionDeniedError
from app.catalog_service import CatalogService
from app.auth_service import AuthService
from app.notification_service import NotificationService


class StockService:
    def __init__(self, db: Database, catalog: CatalogService, auth: AuthService, notifications: NotificationService):
        self.db = db
        self.catalog = catalog
        self.auth = auth
        self.notifications = notifications

    def _require_warehouse_operator(self):
        user = self.auth._require_auth()
        if user.role not in ("admin", "storekeeper"):
            raise PermissionDeniedError("Складские операции доступны только кладовщику и администратору.")
        return user

    def register_incoming(self, product_id: int, amount: int, note: str = "") -> StockMovement:
        user = self._require_warehouse_operator()
        validate_strict_int(amount, "amount")
        product = self.catalog.get_product(product_id)
        now = datetime.now().isoformat(timespec="seconds")

        with self.db.connect() as conn:
            conn.execute("UPDATE products SET quantity = quantity + ? WHERE id = ?", (amount, product_id))
            cur = conn.execute(
                """
                INSERT INTO stock_movements (product_id, user_id, movement_type, amount, timestamp, note)
                VALUES (?, ?, 'in', ?, ?, ?)
                """,
                (product_id, user.user_id, amount, now, note),
            )
            mid = cur.lastrowid

        self.auth.log_action(user.user_id, "STOCK_IN", f"Приход товара ID {product_id}: +{amount} шт.")
        return StockMovement(mid, product_id, user.user_id, "in", amount, now, note)

    def register_outgoing(self, product_id: int, amount: int, note: str = "") -> StockMovement:
        user = self._require_warehouse_operator()
        validate_strict_int(amount, "amount")
        product = self.catalog.get_product(product_id)

        if amount > product.quantity:
            raise ValueError(
                f"Недостаточно товара '{product.name}' на складе (доступно: {product.quantity}, запрошено: {amount})."
            )

        new_qty = product.quantity - amount
        now = datetime.now().isoformat(timespec="seconds")

        with self.db.connect() as conn:
            conn.execute("UPDATE products SET quantity = ? WHERE id = ?", (new_qty, product_id))
            cur = conn.execute(
                """
                INSERT INTO stock_movements (product_id, user_id, movement_type, amount, timestamp, note)
                VALUES (?, ?, 'out', ?, ?, ?)
                """,
                (product_id, user.user_id, amount, now, note),
            )
            mid = cur.lastrowid

        self.auth.log_action(user.user_id, "STOCK_OUT", f"Списание товара ID {product_id}: -{amount} шт.")

        # Автоматическое уведомление менеджерам при достижении дефицита
        if new_qty < product.min_stock:
            self.notifications.notify_role(
                "manager",
                "LOW_STOCK",
                f"Дефицит товара '{product.name}' (ID {product_id}): остаток {new_qty} шт. при пороге {product.min_stock} шт.",
            )

        return StockMovement(mid, product_id, user.user_id, "out", amount, now, note)

    def get_movements_history(
        self,
        product_id: Optional[int] = None,
        movement_type: Optional[Literal["in", "out"]] = None,
    ) -> List[StockMovement]:
        """Персонализация: кладовщик видит только свои операции, админ и менеджер — все."""
        user = self.auth._require_auth()
        query = "SELECT * FROM stock_movements WHERE 1=1"
        params = []

        if user.role == "storekeeper":
            query += " AND user_id = ?"
            params.append(user.user_id)

        if product_id is not None:
            validate_strict_int(product_id, "product_id")
            query += " AND product_id = ?"
            params.append(product_id)

        if movement_type is not None:
            if movement_type not in ("in", "out"):
                raise ValueError("Тип операции должен быть 'in' или 'out'.")
            query += " AND movement_type = ?"
            params.append(movement_type)

        query += " ORDER BY id"
        with self.db.connect() as conn:
            rows = conn.execute(query, params).fetchall()

        return [
            StockMovement(
                movement_id=r["id"],
                product_id=r["product_id"],
                user_id=r["user_id"],
                movement_type=r["movement_type"],
                amount=r["amount"],
                timestamp=r["timestamp"],
                note=r["note"],
            )
            for r in rows
        ]

    # --- АЛГОРИТМ №1: Расчёт остатков по журналу операций ---
    def calculate_stock_from_history(self, product_id: int) -> Dict[str, int | bool]:
        product = self.catalog.get_product(product_id)
        with self.db.connect() as conn:
            rows = conn.execute(
                "SELECT movement_type, amount FROM stock_movements WHERE product_id = ?", (product_id,)
            ).fetchall()

        total_in = sum(r["amount"] for r in rows if r["movement_type"] == "in")
        total_out = sum(r["amount"] for r in rows if r["movement_type"] == "out")
        calculated_balance = total_in - total_out

        return {
            "product_id": product_id,
            "total_in": total_in,
            "total_out": total_out,
            "calculated_balance": calculated_balance,
            "actual_balance": product.quantity,
            "is_consistent": calculated_balance == product.quantity,
        }

    # --- АЛГОРИТМ №2: Выявление дефицита ---
    def detect_deficit(self, target_multiplier: Decimal = Decimal("1.5")) -> List[dict]:
        self.auth._require_auth()
        if isinstance(target_multiplier, float):
            raise TypeError("Используйте Decimal вместо float для target_multiplier.")
        if target_multiplier < Decimal("1.0"):
            raise ValueError("Коэффициент целевого запаса не может быть меньше 1.0.")

        products = self.catalog.list_all_products()
        deficit_items = []
        for product in products:
            if product.is_deficit():
                shortage = product.min_stock - product.quantity
                target_stock = int(
                    (Decimal(product.min_stock) * target_multiplier).to_integral_value(rounding=ROUND_HALF_UP)
                )
                recommended_order = max(shortage, target_stock - product.quantity)
                estimated_cost = (Decimal(recommended_order) * product.price).quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                deficit_items.append({
                    "product_id": product.product_id,
                    "product_name": product.name,
                    "supplier_id": product.supplier_id,
                    "current_quantity": product.quantity,
                    "min_stock": product.min_stock,
                    "shortage": shortage,
                    "recommended_order": recommended_order,
                    "estimated_cost": estimated_cost,
                    "priority": "КРИТИЧЕСКИЙ" if product.quantity == 0 else "ВЫСОКИЙ",
                })

        deficit_items.sort(key=lambda item: (item["current_quantity"] > 0, -item["shortage"]))
        return deficit_items
