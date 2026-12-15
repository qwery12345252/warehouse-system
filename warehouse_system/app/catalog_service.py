from typing import Dict, List, Optional
from app.models import Category, Supplier, Product


class CatalogService:
    def __init__(self):
        self.categories: Dict[int, Category] = {}
        self.suppliers: Dict[int, Supplier] = {}
        self.products: Dict[int, Product] = {}

    def add_category(self, category: Category) -> Category:
        if category.category_id in self.categories:
            raise ValueError(f"Категория с ID {category.category_id} уже существует.")
        self.categories[category.category_id] = category
        return category

    def add_supplier(self, supplier: Supplier) -> Supplier:
        if supplier.supplier_id in self.suppliers:
            raise ValueError(f"Поставщик с ID {supplier.supplier_id} уже существует.")
        self.suppliers[supplier.supplier_id] = supplier
        return supplier

    def add_product(self, product: Product) -> Product:
        if product.product_id in self.products:
            raise ValueError(f"Товар с ID {product.product_id} уже существует.")
        if product.category_id not in self.categories:
            raise KeyError(f"Категория с ID {product.category_id} не найдена.")
        if product.supplier_id not in self.suppliers:
            raise KeyError(f"Поставщик с ID {product.supplier_id} не найден.")
        self.products[product.product_id] = product
        return product

    def update_product_price(self, product_id: int, new_price: float) -> Product:
        product = self.get_product(product_id)
        if new_price < 0:
            raise ValueError("Цена не может быть отрицательной.")
        product.price = new_price
        return product

    def delete_product(self, product_id: int) -> None:
        product = self.get_product(product_id)
        if product.quantity > 0:
            raise RuntimeError(
                f"Нельзя удалить товар '{product.name}', пока на складе есть остаток ({product.quantity} шт.)."
            )
        del self.products[product_id]

    def get_product(self, product_id: int) -> Product:
        if product_id not in self.products:
            raise KeyError(f"Товар с ID {product_id} не найден.")
        return self.products[product_id]

    def list_all_products(self) -> List[Product]:
        return list(self.products.values())
