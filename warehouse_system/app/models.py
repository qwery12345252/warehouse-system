from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal


@dataclass
class Category:
    category_id: int
    name: str
    description: str = ""

    def __post_init__(self):
        if self.category_id <= 0:
            raise ValueError("ID категории должен быть положительным числом.")
        if not self.name or not self.name.strip():
            raise ValueError("Название категории не может быть пустым.")
        self.name = self.name.strip()

    def rename(self, new_name: str) -> None:
        if not new_name or not new_name.strip():
            raise ValueError("Новое название категории не может быть пустым.")
        self.name = new_name.strip()


@dataclass
class Supplier:
    supplier_id: int
    name: str
    contact_email: str
    phone: str = ""

    def __post_init__(self):
        if self.supplier_id <= 0:
            raise ValueError("ID поставщика должен быть положительным числом.")
        if not self.name or not self.name.strip():
            raise ValueError("Название поставщика не может быть пустым.")
        if "@" not in self.contact_email:
            raise ValueError("Некорректный email поставщика.")
        self.name = self.name.strip()

    def update_contacts(self, email: str, phone: str) -> None:
        if "@" not in email:
            raise ValueError("Некорректный email поставщика.")
        self.contact_email = email
        self.phone = phone


@dataclass
class Product:
    product_id: int
    name: str
    category_id: int
    supplier_id: int
    price: float
    min_stock: int
    quantity: int = 0

    def __post_init__(self):
        if self.product_id <= 0:
            raise ValueError("ID товара должен быть положительным.")
        if not self.name or not self.name.strip():
            raise ValueError("Название товара не может быть пустым.")
        if self.price < 0:
            raise ValueError("Цена товара не может быть отрицательной.")
        if self.min_stock < 0:
            raise ValueError("Минимальный остаток не может быть отрицательным.")
        if self.quantity < 0:
            raise ValueError("Текущий остаток не может быть отрицательным.")
        self.name = self.name.strip()

    def increase_stock(self, amount: int) -> None:
        if amount <= 0:
            raise ValueError("Количество поступления должно быть больше нуля.")
        self.quantity += amount

    def decrease_stock(self, amount: int) -> None:
        if amount <= 0:
            raise ValueError("Количество списания должно быть больше нуля.")
        if amount > self.quantity:
            raise ValueError(
                f"Недостаточно товара '{self.name}' на складе (доступно: {self.quantity}, запрошено: {amount})."
            )
        self.quantity -= amount

    def is_deficit(self) -> bool:
        return self.quantity < self.min_stock


@dataclass
class StockMovement:
    movement_id: int
    product_id: int
    movement_type: Literal["in", "out"]
    amount: int
    timestamp: datetime = field(default_factory=datetime.now)
    note: str = ""

    def __post_init__(self):
        if self.movement_type not in ("in", "out"):
            raise ValueError("Тип операции должен быть 'in' (поступление) или 'out' (списание).")
        if self.amount <= 0:
            raise ValueError("Количество в операции должно быть больше нуля.")
