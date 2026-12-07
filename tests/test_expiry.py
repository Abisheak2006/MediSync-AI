from datetime import date, timedelta

import pytest

from core.expiry_analysis import BatchExpiry, analyze_batch_expiry, classify_expiry, fefo_order


def test_fefo_sort_and_batch_level_consumption_estimate():
    today = date(2026, 1, 1)
    batches = [
        BatchExpiry("later", 20, today + timedelta(days=10)),
        BatchExpiry("first", 5, today + timedelta(days=2)),
    ]
    assert [batch.batch_id for batch in fefo_order(batches)] == ["first", "later"]
    results = analyze_batch_expiry(batches, average_daily_demand=2, as_of=today)
    assert [result.estimated_consumed_before_expiry for result in results] == [4, 16]
    assert [result.estimated_at_risk_quantity for result in results] == [1, 4]


def test_expired_batches_are_not_counted_as_usable():
    today = date(2026, 1, 1)
    [result] = analyze_batch_expiry([BatchExpiry("expired", 12, today - timedelta(days=1))], 4, today)
    assert result.status == "Expired"
    assert result.estimated_consumed_before_expiry == 0
    assert result.estimated_at_risk_quantity == 12


def test_expiry_windows_and_zero_demand():
    today = date(2026, 1, 1)
    assert classify_expiry(-1) == "Expired"
    assert classify_expiry(7) == "Within 7 days"
    assert classify_expiry(15) == "Within 15 days"
    assert classify_expiry(30) == "Within 30 days"
    assert classify_expiry(60) == "Within 60 days"
    [result] = analyze_batch_expiry([BatchExpiry("new", 10, today + timedelta(days=4))], 0, today)
    assert result.estimated_at_risk_quantity == 10


def test_negative_demand_or_batch_quantity_is_rejected():
    with pytest.raises(ValueError):
        analyze_batch_expiry([], -1)
    with pytest.raises(ValueError):
        analyze_batch_expiry([BatchExpiry("bad", -1, date(2026, 2, 1))], 1, date(2026, 1, 1))