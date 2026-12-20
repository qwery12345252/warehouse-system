from decimal import Decimal
from typing import List, Union
from app.database import Database
from app.models import Category, Supplier, Product, to_money, PermissionDeniedError
from app.auth_service import AuthService


class CatalogService:
    def __init__(self, db: Database, auth: AuthService):
        self.db = db
        self.auth = auth

    def _require_catalog_editor(self):
        user = self.auth._require_auth()
        if user.role not in ("admin", "manager"):
            raise PermissionDeniedError("Изменение справочников и товаров доступно только администратору и менеджеру.")
        return user

    def add_category(self, category: Category) -> Category:
        user = self._require_catalog_editor()
        with self.db.connect() as conn:
            exists = conn.execute("SELECT 1 FROM categories WHERE id = ?", (category.category_id,)).fetchone()
            if exists:
                raise ValueError(f"Категория с ID {category.category_id} уже существует.")
            conn.execute(
                "INSERT INTO categories (id, name, description) VALUES (?, ?, ?)",
                (category.category_id, category.name, category.description),
            )
        self.auth.log_action(user.user_id, "ADD_CATEGORY", f"Добавлена категория '{category.name}'")
        return category

    def add_supplier(self, supplier: Supplier) -> Supplier:
        user = self._require_catalog_editor()
        with self.db.connect() as conn:
            exists = conn.execute("SELECT 1 FROM suppliers WHERE id = ?", (supplier.supplier_id,)).fetchone()
            if exists:
                raise ValueError(f"Поставщик с ID {supplier.supplier_id} уже существует.")
            conn.execute(
                "INSERT INTO suppliers (id, name, contact_email, phone) VALUES (?, ?, ?, ?)",
                (supplier.supplier_id, supplier.name, supplier.contact_email, supplier.phone),
            )
        self.auth.log_action(user.user_id, "ADD_SUPPLIER", f"Добавлен поставщик '{supplier.name}'")
        return supplier

    def add_product(self, product: Product) -> Product:
        user = self._require_catalog_editor()
        if product.quantity != 0:
            raise ValueError("Нельзя создать товар с ненулевым остатком напрямую. Оформите поступление.")

        with self.db.connect() as conn:
            exists = conn.execute("SELECT 1 FROM products WHERE id = ?", (product.product_id,)).fetchone()
            if exists:
                raise ValueError(f"Товар с ID {product.product_id} уже существует или использовался ранее.")
            if not conn.execute("SELECT 1 FROM categories WHERE id = ?", (product.category_id,)).fetchone():
                raise KeyError(f"Категория с ID {product.category_id} не найдена.")
            if not conn.execute("SELECT 1 FROM suppliers WHERE id = ?", (product.supplier_id,)).fetchone():
                raise KeyError(f"Поставщик с ID {product.supplier_id} не найдена.")

            conn.execute(
                """
                INSERT INTO products (id, name, category_id, supplier_id, price, min_stock, quantity, is_deleted)
                VALUES (?, ?, ?, ?, ?, ?, 0, 0)
                """,
                (
                    product.product_id,
                    product.name,
                    product.category_id,
                    product.supplier_id,
                    str(product.price),
                    product.min_stock,
                ),
            )
        self.auth.log_action(user.user_id, "ADD_PRODUCT", f"Добавлен товар '{product.name}' (ID {product.product_id})")
        return product

    def update_product_price(self, product_id: int, new_price: Union[Decimal, str, int]) -> Product:
        user = self._require_catalog_editor()
        price_dec = to_money(new_price)
        product = self.get_product(product_id)

        with self.db.connect() as conn:
            conn.execute("UPDATE products SET price = ? WHERE id = ?", (str(price_dec), product_id))

        self.auth.log_action(user.user_id, "UPDATE_PRICE", f"Цена товара ID {product_id} изменена на {price_dec}")
        product.price = price_dec
        return product

    def delete_product(self, product_id: int) -> None:
        user = self._require_catalog_editor()
        product = self.get_product(product_id)
        if product.quantity > 0:
            raise RuntimeError(f"Нельзя удалить товар '{product.name}', пока есть остаток ({product.quantity} шт.).")

        with self.db.connect() as conn:
            mov = conn.execute("SELECT 1 FROM stock_movements WHERE product_id = ?", (product_id,)).fetchone()
            if mov:
                raise RuntimeError(f"Нельзя удалить товар '{product.name}', так как есть история операций.")
            conn.execute("UPDATE products SET is_deleted = 1 WHERE id = ?", (product_id,))

        self.auth.log_action(user.user_id, "DELETE_PRODUCT", f"Удалён товар ID {product_id}")

    def get_product(self, product_id: int) -> Product:
        self.auth._require_auth()
        with self.db.connect() as conn:
            row = conn.execute(
                "SELECT * FROM products WHERE id = ? AND is_deleted = 0", (product_id,)
            ).fetchone()
        if not row:
            raise KeyError(f"Товар с ID {product_id} не найден.")
        return Product(
            product_id=row["id"],
            name=row["name"],
            category_id=row["category_id"],
            supplier_id=row["supplier_id"],
            price=Decimal(row["price"]),
            min_stock=row["min_stock"],
            quantity=row["quantity"],
        )

    def list_all_products(self) -> List[Product]:
        self.auth._require_auth()
        with self.db.connect() as conn:
            rows = conn.execute("SELECT * FROM products WHERE is_deleted = 0 ORDER BY id").fetchall()
        return [
            Product(
                product_id=r["id"],
                name=r["name"],
                category_id=r["category_id"],
                supplier_id=r["supplier_id"],
                price=Decimal(r["price"]),
                min_stock=r["min_stock"],
                quantity=r["quantity"],
            )
            for r in rows
        ]