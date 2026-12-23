import sqlite3
from datetime import datetime
from decimal import Decimal
from typing import List, Union
from app.database import Database
from app.models import Category, Supplier, Product, to_money, validate_strict_int, PermissionDeniedError
from app.auth_service import AuthService

class CatalogService:
    def __init__(self, db: Database, auth: AuthService):
        self.db = db
        self.auth = auth

    def _require_catalog_editor(self):
        user = self.auth._require_auth()
        if user.role not in ("admin", "manager"):
            raise PermissionDeniedError("Управление каталогом доступно только администратору и менеджеру.")
        return user

    def _ensure_relations_exist(self, conn: sqlite3.Connection, category_id: int, supplier_id: int) -> None:
        if not conn.execute("SELECT 1 FROM categories WHERE id = ?", (category_id,)).fetchone():
            raise KeyError(f"Категория с ID {category_id} не найдена.")
        if not conn.execute("SELECT 1 FROM suppliers WHERE id = ?", (supplier_id,)).fetchone():
            raise KeyError(f"Поставщик с ID {supplier_id} не найдена.")

    def add_category(self, category: Category) -> Category:
        user = self._require_catalog_editor()
        try:
            with self.db.connect() as conn:
                conn.execute(
                    "INSERT INTO categories (id, name, description) VALUES (?, ?, ?)",
                    (category.category_id, category.name, category.description),
                )
        except sqlite3.IntegrityError:
            raise ValueError(f"Категория с ID {category.category_id} уже существует.")
        self.auth.log_action(
            user.user_id, "ADD_CATEGORY", f"Добавлена категория '{category.name}'", "Category", str(category.category_id)
        )
        return category

    def add_supplier(self, supplier: Supplier) -> Supplier:
        user = self._require_catalog_editor()
        try:
            with self.db.connect() as conn:
                conn.execute(
                    "INSERT INTO suppliers (id, name, contact_email, phone) VALUES (?, ?, ?, ?)",
                    (supplier.supplier_id, supplier.name, supplier.contact_email, supplier.phone),
                )
        except sqlite3.IntegrityError:
            raise ValueError(f"Поставщик с ID {supplier.supplier_id} уже существует.")
        self.auth.log_action(
            user.user_id, "ADD_SUPPLIER", f"Добавлен поставщик '{supplier.name}'", "Supplier", str(supplier.supplier_id)
        )
        return supplier

    def add_product(self, product: Product) -> Product:
        user = self._require_catalog_editor()
        if product.quantity != 0:
            raise ValueError("Нельзя создать товар с ненулевым остатком напрямую. Оформите поступление.")

        with self.db.connect() as conn:
            if conn.execute("SELECT 1 FROM products WHERE id = ?", (product.product_id,)).fetchone():
                raise ValueError(f"Товар с ID {product.product_id} уже существует или использовался ранее.")
            self._ensure_relations_exist(conn, product.category_id, product.supplier_id)
            conn.execute(
                """
                INSERT INTO products (id, name, category_id, supplier_id, price, min_stock, quantity, is_deleted, archived_at)
                VALUES (?, ?, ?, ?, ?, ?, 0, 0, NULL)
                """,
                (product.product_id, product.name, product.category_id, product.supplier_id, str(product.price), product.min_stock),
            )
        self.auth.log_action(
            user.user_id, "ADD_PRODUCT", f"Добавлен товар '{product.name}'", "Product", str(product.product_id)
        )
        return product

    def update_product(
        self,
        product_id: int,
        name: str,
        category_id: int,
        supplier_id: int,
        new_price: Union[Decimal, str, int],
        min_stock: int,
    ) -> Product:
        user = self._require_catalog_editor()
        old_product = self.get_product(product_id)

        if not isinstance(name, str) or not name.strip():
            raise ValueError("Название товара не может быть пустым.")
        validate_strict_int(category_id, "category_id")
        validate_strict_int(supplier_id, "supplier_id")
        validate_strict_int(min_stock, "min_stock", allow_zero=True)
        price_dec = to_money(new_price)
        clean_name = name.strip()

        with self.db.connect() as conn:
            self._ensure_relations_exist(conn, category_id, supplier_id)
            conn.execute(
                """
                UPDATE products
                SET name = ?, category_id = ?, supplier_id = ?, price = ?, min_stock = ?
                WHERE id = ? AND is_deleted = 0
                """,
                (clean_name, category_id, supplier_id, str(price_dec), min_stock, product_id),
            )

        self.auth.log_action(
            user.user_id,
            "UPDATE_PRODUCT",
            f"Обновлена карточка товара ID {product_id}",
            "Product",
            str(product_id),
            old_value=f"{old_product.name}, цена {old_product.price}, порог {old_product.min_stock}",
            new_value=f"{clean_name}, цена {price_dec}, порог {min_stock}",
        )
        return self.get_product(product_id)

    def update_product_price(self, product_id: int, new_price: Union[Decimal, str, int]) -> Product:
        product = self.get_product(product_id)
        return self.update_product(product_id, product.name, product.category_id, product.supplier_id, new_price, product.min_stock)

    def get_product_any(self, product_id: int) -> Product:
        """Возвращает товар независимо от того, активен он или в архиве."""
        self.auth._require_auth()
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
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
            is_archived=bool(row["is_deleted"]),
            archived_at=row["archived_at"],
        )

    def archive_product(self, product_id: int, reason: str = "Вывод из ассортимента") -> Product:
        """Переводит товар в архив с сохранением даты архивации и проверкой бизнес-ограничений."""
        user = self._require_catalog_editor()
        product = self.get_product_any(product_id)

        if product.is_archived:
            raise RuntimeError(f"Товар '{product.name}' (ID {product_id}) уже находится в архиве.")
        if product.quantity > 0:
            raise RuntimeError(
                f"Нельзя архивировать товар '{product.name}', пока на складе есть остаток ({product.quantity} шт.)."
            )

        now = datetime.now().isoformat(timespec="seconds")
        with self.db.connect() as conn:
            conn.execute(
                "UPDATE products SET is_deleted = 1, archived_at = ? WHERE id = ?",
                (now, product_id),
            )

        self.auth.log_action(
            user.user_id,
            "ARCHIVE_PRODUCT",
            f"Товар '{product.name}' (ID {product_id}) перемещён в архив. Причина: {reason}",
            "Product",
            str(product_id),
            "SUCCESS",
            old_value="active",
            new_value=f"archived ({now})",
        )
        return self.get_product_any(product_id)

    def delete_product(self, product_id: int) -> None:
        """Псевдоним для архивирования товара."""
        self.archive_product(product_id)

    def restore_product(self, product_id: int) -> Product:
        """Восстанавливает товар из архива с проверкой отсутствия конфликтов."""
        user = self._require_catalog_editor()
        product = self.get_product_any(product_id)

        if not product.is_archived:
            raise RuntimeError(f"Товар '{product.name}' (ID {product_id}) не находится в архиве.")

        with self.db.connect() as conn:
            self._ensure_relations_exist(conn, product.category_id, product.supplier_id)
            conflict = conn.execute(
                "SELECT id FROM products WHERE is_deleted = 0 AND LOWER(name) = ? AND id != ?",
                (product.name.lower(), product_id),
            ).fetchone()
            if conflict:
                raise RuntimeError(
                    f"Конфликт при восстановлении: активный товар с названием '{product.name}' уже существует (ID {conflict['id']})."
                )
            conn.execute(
                "UPDATE products SET is_deleted = 0, archived_at = NULL WHERE id = ?",
                (product_id,),
            )

        self.auth.log_action(
            user.user_id,
            "RESTORE_PRODUCT",
            f"Товар '{product.name}' (ID {product_id}) восстановлен из архива",
            "Product",
            str(product_id),
            "SUCCESS",
            old_value=f"archived ({product.archived_at})",
            new_value="active",
        )
        return self.get_product(product_id)

    def get_product(self, product_id: int) -> Product:
        self.auth._require_auth()
        with self.db.connect() as conn:
            row = conn.execute("SELECT * FROM products WHERE id = ? AND is_deleted = 0", (product_id,)).fetchone()
        if not row:
            raise KeyError(f"Товар с ID {product_id} не найден среди активных.")
        return Product(
            product_id=row["id"],
            name=row["name"],
            category_id=row["category_id"],
            supplier_id=row["supplier_id"],
            price=Decimal(row["price"]),
            min_stock=row["min_stock"],
            quantity=row["quantity"],
            is_archived=False,
            archived_at=None,)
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

    def list_archived_products(self) -> List[Product]:
        self.auth._require_auth()
        with self.db.connect() as conn:
            rows = conn.execute("SELECT * FROM products WHERE is_deleted = 1 ORDER BY archived_at DESC").fetchall()
        return [
            Product(
                product_id=r["id"],
                name=r["name"],
                category_id=r["category_id"],
                supplier_id=r["supplier_id"],
                price=Decimal(r["price"]),
                min_stock=r["min_stock"],
                quantity=r["quantity"],
                is_archived=True,
                archived_at=r["archived_at"],
            )
            for r in rows
        ]
