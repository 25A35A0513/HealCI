from demo_repo.billing import (
    apply_discount,
    calculate_average_item_price,
    calculate_invoice_total,
)
from demo_repo.models import CustomerOrder, OrderItem

def test_average_item_price_empty_order():
    empty_order = CustomerOrder(order_id="ORD-001", items=[])
    assert calculate_average_item_price(empty_order) == 0.0

def test_apply_unknown_discount_code():
    assert apply_discount(100.0, "EXPIRED99") == 100.0

def test_calculate_invoice_total_valid_order():
    order = CustomerOrder(
        order_id="ORD-002",
        items=[
            OrderItem(sku="KB-01", unit_price=50.0, quantity=2),
            OrderItem(sku="MS-02", unit_price=25.0, quantity=1),
        ],
        discount_code="WELCOME10",
        tax_rate=0.10,
    )
    # Subtotal = 125.0 -> 10% off = 112.5 -> +10% tax = 123.75
    assert calculate_invoice_total(order) == 123.75
