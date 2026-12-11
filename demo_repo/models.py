from dataclasses import dataclass
from typing import Optional

@dataclass
class OrderItem:
    sku: str
    unit_price: float
    quantity: int

@dataclass
class CustomerOrder:
    order_id: str
    items: list[OrderItem]
    discount_code: Optional[str] = None
    tax_rate: float = 0.08
