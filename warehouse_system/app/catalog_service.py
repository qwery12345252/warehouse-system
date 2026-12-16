from decimal import Decimal
from typing import Dict, List, Set, Union
from app.models import Category, Supplier, Product, to_money


class CatalogService:
    def __init__(self):
        self.categories: Dict[int, Category] = {}
        self.suppliers: Dict[int, Supplier] = {}
        self.products: Dict[int, Product] = {}
        self.used_product_ids: Set[int] = set()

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
        if product.product_id in self.products or product.product_id in self.used_product_ids:
            raise ValueError(f"Товар с ID {product.product_id} уже существует или использовался ранее.")
        if product.category_id not in self.categories:
            raise KeyError(f"Категория с ID {product.category_id} не найдена.")
        if product.supplier_id not in self.suppliers:
            raise KeyError(f"Поставщик с ID {product.supplier_id} не найден.")
        self.products[product.product_id] = product
        self.used_product_ids.add(product.product_id)
        return product

    def update_product_price(self, product_id: int, new_price: Union[Decimal, str, int]) -> Product:
        product = self.get_product(product_id)
        product.price = to_money(new_price)
        return product

    def delete_product(self, product_id: int, has_movements: bool = False) -> None:
        product = self.get_product(product_id)
        if product.quantity > 0:
            raise RuntimeError(
                f"Нельзя удалить товар '{product.name}', пока на складе есть остаток ({product.quantity} шт.)."
            )
        if has_movements:
            raise RuntimeError(
                f"Нельзя удалить товар '{product.name}', так как по нему есть история складских операций."
            )
        del self.products[product_id]

    def get_product(self, product_id: int) -> Product:
        if product_id not in self.products:
            raise KeyError(f"Товар с ID {product_id} не найден.")
        return self.products[product_id]

    def list_all_products(self) -> List[Product]:
        return list(self.products.values())
