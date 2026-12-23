from typing import Any, Dict, List
from app.database import Database
from app.models import validate_strict_int, PermissionDeniedError
from app.auth_service import AuthService
from app.catalog_service import CatalogService
from app.stock_service import StockService

class BulkService:
    def __init__(self, db: Database, catalog: CatalogService, stock: StockService, auth: AuthService):
        self.db = db
        self.catalog = catalog
        self.stock = stock
        self.auth = auth

    def bulk_incoming(self, product_ids: List[int], amount: int, note: str = "Массовая поставка") -> Dict[str, Any]:
        """Массовое поступление одинакового количества товара по списку ID."""
        user = self.auth._require_auth()
        if user.role not in ("admin", "storekeeper"):
            raise PermissionDeniedError("Массовое поступление доступно только кладовщику и администратору.")
        if not product_ids:
            raise ValueError("Не выбрано ни одного товара для массовой операции.")
        validate_strict_int(amount, "amount")

        succeeded: List[int] = []
        failed: List[Dict[str, Any]] = []

        for pid in dict.fromkeys(product_ids):
            try:
                self.stock.register_incoming(pid, amount, note)
                succeeded.append(pid)
            except Exception as e:
                failed.append({"product_id": pid, "reason": str(e)})

        self.auth.log_action(
            user.user_id,
            "BULK_STOCK_IN",
            f"Массовый приход (+{amount} шт.): успешно {len(succeeded)}, ошибок {len(failed)}",
            "Product",
            ",".join(map(str, succeeded)) or "-",
            "SUCCESS" if not failed else "PARTIAL",
        )
        return {
            "selected_count": len(dict.fromkeys(product_ids)),
            "succeeded": succeeded,
            "failed": failed,
        }

    def bulk_change_category(self, product_ids: List[int], new_category_id: int) -> Dict[str, Any]:
        """Массовое изменение категории для выбранных товаров."""
        user = self.auth._require_auth()
        if user.role not in ("admin", "manager"):
            raise PermissionDeniedError("Массовое изменение категории доступно только менеджеру и администратору.")
        if not product_ids:
            raise ValueError("Не выбрано ни одного товара для изменения категории.")
        validate_strict_int(new_category_id, "new_category_id")

        with self.db.connect() as conn:
            if not conn.execute("SELECT 1 FROM categories WHERE id = ?", (new_category_id,)).fetchone():
                raise KeyError(f"Целевая категория с ID {new_category_id} не найдена.")

        succeeded: List[int] = []
        failed: List[Dict[str, Any]] = []

        for pid in dict.fromkeys(product_ids):
            try:
                prod = self.catalog.get_product(pid)
                self.catalog.update_product(
                    pid, prod.name, new_category_id, prod.supplier_id, prod.price, prod.min_stock
                )
                succeeded.append(pid)
            except Exception as e:
                failed.append({"product_id": pid, "reason": str(e)})

        self.auth.log_action(
            user.user_id,
            "BULK_CHANGE_CATEGORY",
            f"Массовая смена категории на ID {new_category_id}: успешно {len(succeeded)}, ошибок {len(failed)}",
            "Product",
            ",".join(map(str, succeeded)) or "-",
            "SUCCESS" if not failed else "PARTIAL",
        )
        return {
            "selected_count": len(dict.fromkeys(product_ids)),
            "succeeded": succeeded,
            "failed": failed,
        }
