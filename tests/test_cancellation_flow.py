"""Testy przebiegu anulowania w konsoli na kopii danych (AC5-AC10)."""

import json
import shutil
from datetime import datetime, timedelta

import pytest

import main
import orders
import storage


# ORD-0002: PAID / TRANSFER, ORD-0011: NEW / CASH_ON_DELIVERY, ORD-0004: SHIPPED
PAID_CREATED_AT = datetime(2026, 5, 3, 14, 40, 0)


@pytest.fixture
def data_directory(tmp_path, monkeypatch):
    """Podmienia katalog danych, aby testy nie zmieniały plików projektu."""
    target = tmp_path / "data"
    shutil.copytree(storage.DATA_DIRECTORY, target)
    monkeypatch.setattr(storage, "DATA_DIRECTORY", target)
    return target


@pytest.fixture
def run(monkeypatch, capsys):
    """Uruchamia anulowanie z podanymi odpowiedziami i zwraca wydruk."""

    def _run(*answers):
        remaining = iter(answers)
        monkeypatch.setattr("builtins.input", lambda prompt="": next(remaining))
        main.handle_order_cancellation()
        assert next(remaining, None) is None, "Nie wykorzystano wszystkich odpowiedzi"
        return capsys.readouterr().out

    return _run


def set_times(monkeypatch, *times):
    values = iter(times)
    monkeypatch.setattr(orders, "get_current_datetime", lambda: next(values))


def read_orders(data_directory):
    return json.loads((data_directory / "orders.json").read_text(encoding="utf-8"))


def test_confirmed_cancellation_is_saved(data_directory, run):
    before = read_orders(data_directory)

    output = run("ord-0011", "T")

    after = read_orders(data_directory)
    expected = [
        {**order, "status": "CANCELLED"} if order["id"] == "ORD-0011" else order
        for order in before
    ]
    assert after == expected
    assert "ORD-0011 zostało anulowane" in output
    assert "zwrot" not in output


def test_transfer_order_shows_refund_information(data_directory, run, monkeypatch):
    now = PAID_CREATED_AT + timedelta(minutes=10)
    set_times(monkeypatch, now, now)

    output = run("ORD-0002", "tak")

    assert "ręczny zwrot środków" in output


@pytest.mark.parametrize("answers", [("N",), ("",), ("może", "nie")])
def test_refused_confirmation_changes_nothing(data_directory, run, answers):
    before = (data_directory / "orders.json").read_bytes()

    output = run("ORD-0011", *answers)

    assert (data_directory / "orders.json").read_bytes() == before
    assert "nie zostało zmienione" in output


def test_limit_exceeded_during_confirmation_is_rejected(
    data_directory, run, monkeypatch
):
    before = (data_directory / "orders.json").read_bytes()
    set_times(
        monkeypatch,
        PAID_CREATED_AT + timedelta(minutes=30),
        PAID_CREATED_AT + timedelta(minutes=30, seconds=1),
    )

    output = run("ORD-0002", "T")

    assert (data_directory / "orders.json").read_bytes() == before
    assert "Przekroczono limit 30 minut" in output


@pytest.mark.parametrize(
    ("order_id", "message"),
    [
        ("123", "powinno mieć format"),
        ("", "powinno mieć format"),
        ("ORD-9999", "Nie znaleziono zamówienia"),
        ("ORD-0004", "SHIPPED"),
    ],
)
def test_rejected_request_ends_without_confirmation(
    data_directory, run, order_id, message
):
    before = (data_directory / "orders.json").read_bytes()

    output = run(order_id)

    assert (data_directory / "orders.json").read_bytes() == before
    assert message in output


def test_cancelled_order_stays_in_list_details_and_report(
    data_directory, run, monkeypatch, capsys
):
    report_before = orders.build_order_report(orders.load_orders())
    run("ORD-0011", "T")
    report_after = orders.build_order_report(orders.load_orders())

    assert report_after["order_count"] == report_before["order_count"]
    assert report_after["total_value"] == report_before["total_value"]
    assert report_after["status_counts"]["CANCELLED"] == (
        report_before["status_counts"]["CANCELLED"] + 1
    )

    main.handle_order_list()
    assert "ORD-0011" in capsys.readouterr().out
    monkeypatch.setattr("builtins.input", lambda prompt="": "ORD-0011")
    main.handle_order_search()
    assert "Status: CANCELLED" in capsys.readouterr().out
