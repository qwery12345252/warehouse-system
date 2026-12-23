from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Literal, Union

VALID_ROLES = ("admin", "storekeeper", "manager")


class PermissionDeniedError(PermissionError):
    """Исключение при попытке выполнить операцию без соответствующих прав."""


def validate_strict_int(value: int, field_name: str, allow_zero: bool = False) -> int:
    if type(value) is not int:
        raise TypeError(f"Поле '{field_name}' должно быть целым числом (int), получено: {type(value).__name__}.")
    if allow_zero:
        if value < 0:
            raise ValueError(f"Поле '{field_name}' не может быть отрицательным.")
    else:
        if value <= 0:
            raise ValueError(f"Поле '{field_name}' должно быть больше нуля.")
    return value


def to_money(value: Union[Decimal, str, int]) -> Decimal:
    if isinstance(value, float):
        raise TypeError("Для денежных значений используйте Decimal, str или int вместо float.")
    try:
        dec = Decimal(str(value)) if isinstance(value, int) else Decimal(value)
    except (InvalidOperation, TypeError):
        raise ValueError(f"Некорректное денежное значение: {value}")
    if not dec.is_finite() or dec < Decimal("0"):
        raise ValueError("Цена не может быть отрицательной или бесконечной.")
    return dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass
class User:
    user_id: int
    username: str
    full_name: str
    email: str
    role: Literal["admin", "storekeeper", "manager"]
    is_active: bool = True
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))


@dataclass
class Notification:
    notification_id: int
    user_id: int
    event_type: str
    message: str
    is_read: bool = False
    created_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))


@dataclass
class AuditLog:
    log_id: int
    user_id: Optional[int]
    username: str
    action: str
    entity_type: str
    entity_id: str
    status: str
    old_value: str
    new_value: str
    details: str
    timestamp: str


@dataclass
class Category:
    category_id: int
    name: str
    description: str = ""

    def __post_init__(self):
        validate_strict_int(self.category_id, "category_id")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Название категории не может быть пустым.")
        self.name = self.name.strip()


@dataclass
class Supplier:
    supplier_id: int
    name: str
    contact_email: str
    phone: str = ""

    def __post_init__(self):
        validate_strict_int(self.supplier_id, "supplier_id")
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Название поставщика не может быть пустым.")
        if not isinstance(self.contact_email, str) or "@" not in self.contact_email:
            raise ValueError("Некорректный email поставщика.")
        self.name = self.name.strip()


@dataclass
class Product:
    product_id: int
    name: str
    category_id: int
    supplier_id: int
    price: Union[Decimal, str, int]
    min_stock: int
    quantity: int = 0
    is_archived: bool = False
    archived_at: Optional[str] = None


    def __post_init__(self):
        validate_strict_int(self.product_id, "product_id")
        validate_strict_int(self.category_id, "category_id")
        validate_strict_int(self.supplier_id, "supplier_id")
        validate_strict_int(self.min_stock, "min_stock", allow_zero=True)
        validate_strict_int(self.quantity, "quantity", allow_zero=True)

        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError("Название товара не может быть пустым.")

        self.price: Decimal = to_money(self.price)
        self.name = self.name.strip()

    def is_deficit(self) -> bool:
        return self.quantity < self.min_stock


@dataclass
class StockMovement:
    movement_id: int
    product_id: int
    user_id: int
    movement_type: Literal["in", "out"]
    amount: int
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    note: str = ""
