from demo_repo.models import CustomerOrder

DISCOUNT_TABLE = {
    "WELCOME10": 0.10,
    "VIP20": 0.20,
}

def calculate_average_item_price(order: CustomerOrder) -> float:
    # BUG 1 (Edge-Case Crash): Raises ZeroDivisionError when order.items is empty
    total_qty = sum(item.quantity for item in order.items)
    total_cost = sum(item.unit_price * item.quantity for item in order.items)
    return round(total_cost / total_qty, 2)

def apply_discount(subtotal: float, discount_code: str | None) -> float:
    # BUG 2 (KeyError Crash): Crashes on unknown discount codes instead of returning subtotal
    if not discount_code:
        return subtotal
    rate = DISCOUNT_TABLE[discount_code.upper()]
    return round(subtotal * (1 - rate), 2)

def calculate_invoice_total(order: CustomerOrder) -> float:
    # BUG 3 (Field Name Mismatch): Uses `item.price` instead of `item.unit_price` on OrderItem
    subtotal = sum(item.price * item.quantity for item in order.items)
    discounted = apply_discount(subtotal, order.discount_code)
    total = discounted * (1 + order.tax_rate)
    return round(total, 2)
