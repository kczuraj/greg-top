"""Testy reguł anulowania zamówienia (AC1-AC4, AC7, AC8)."""

from copy import deepcopy
from datetime import datetime, timedelta

import pytest

import orders
from orders import cancel_order, change_order_status, requires_manual_refund


CREATED_AT = datetime(2026, 5, 10, 12, 0, 0)


def make_order(status="NEW", payment_method="CARD"):
    return {
        "id": "ORD-0001",
        "customer_id": "CUS-001",
        "created_at": CREATED_AT.isoformat(timespec="seconds"),
        "status": status,
        "payment_method": payment_method,
        "delivery_method": "COURIER",
        "items": [{"product_id": "PRD-001", "quantity": 1, "unit_price": 329.90}],
        "total": 329.90,
    }


@pytest.fixture
def set_age(monkeypatch):
    """Ustawia bieżący czas na podany odstęp od utworzenia zamówienia."""

    def _set_age(**elapsed):
        now = CREATED_AT + timedelta(**elapsed)
        monkeypatch.setattr(orders, "get_current_datetime", lambda: now)

    return _set_age


@pytest.mark.parametrize("elapsed", [{"minutes": 5}, {"days": 90}])
def test_new_order_can_be_cancelled_without_time_limit(set_age, elapsed):
    set_age(**elapsed)
    order = make_order("NEW")

    cancel_order(order)

    assert order["status"] == "CANCELLED"


@pytest.mark.parametrize(
    ("status", "elapsed"),
    [
        ("PAID", {"minutes": 29, "seconds": 59}),
        ("PAID", {"minutes": 30}),
        ("PAID", {"minutes": 30, "microseconds": 900000}),
        ("PROCESSING", {"minutes": 14, "seconds": 59}),
        ("PROCESSING", {"minutes": 15}),
    ],
)
def test_order_can_be_cancelled_up_to_limit_inclusive(set_age, status, elapsed):
    set_age(**elapsed)
    order = make_order(status)

    cancel_order(order)

    assert order["status"] == "CANCELLED"


@pytest.mark.parametrize(
    ("status", "elapsed", "limit"),
    [
        ("PAID", {"minutes": 30, "seconds": 1}, "30 minut"),
        ("PROCESSING", {"minutes": 15, "seconds": 1}, "15 minut"),
        ("PROCESSING", {"minutes": 20}, "15 minut"),
        ("PAID", {"days": 1, "minutes": 5}, "30 minut"),
    ],
)
def test_order_after_limit_is_rejected_unchanged(set_age, status, elapsed, limit):
    set_age(**elapsed)
    order = make_order(status)
    before = deepcopy(order)

    with pytest.raises(ValueError, match=limit):
        cancel_order(order)

    assert order == before


@pytest.mark.parametrize("status", ["SHIPPED", "DELIVERED", "CANCELLED"])
def test_forbidden_status_is_rejected_with_reason(set_age, status):
    set_age(minutes=1)
    order = make_order(status)
    before = deepcopy(order)

    with pytest.raises(ValueError, match=status):
        cancel_order(order)

    assert order == before


@pytest.mark.parametrize("created_at", [None, "", "wczoraj", "2026-05-10T12:01:00"])
def test_unreliable_creation_date_blocks_time_limited_order(set_age, created_at):
    set_age(seconds=0)
    order = make_order("PAID")
    order["created_at"] = created_at

    with pytest.raises(ValueError, match="utworzenia"):
        cancel_order(order)

    assert order["status"] == "PAID"


def test_creation_date_without_time_is_rejected(monkeypatch):
    just_after_midnight = datetime(2026, 5, 10, 0, 10)
    monkeypatch.setattr(orders, "get_current_datetime", lambda: just_after_midnight)
    order = make_order("PAID")
    order["created_at"] = "2026-05-10"

    with pytest.raises(ValueError, match="niepoprawną datę"):
        cancel_order(order)

    assert order["status"] == "PAID"


def test_cancellation_changes_only_status(set_age):
    set_age(minutes=5)
    order = make_order("PAID")
    expected = {**deepcopy(order), "status": "CANCELLED"}

    cancel_order(order)

    assert order == expected


@pytest.mark.parametrize(
    ("payment_method", "expected"),
    [("CARD", True), ("TRANSFER", True), ("CASH_ON_DELIVERY", False)],
)
def test_manual_refund_depends_on_payment_method(payment_method, expected):
    assert requires_manual_refund(make_order(payment_method=payment_method)) is expected


def test_standard_status_change_still_works():
    order = make_order("DELIVERED")

    change_order_status(order, "NEW")

    assert order["status"] == "NEW"


def test_standard_status_change_does_not_allow_cancelled():
    order = make_order("NEW")

    with pytest.raises(ValueError):
        change_order_status(order, "CANCELLED")

    assert order["status"] == "NEW"
