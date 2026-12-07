from datetime import date
from math import inf

import pytest

from core.forecasting import (
    average_daily_consumption,
    calculate_reorder_point,
    classify_stock_risk,
    days_until_stockout,
    predict_stockout,
)


def test_average_daily_consumption_includes_unrecorded_days():
    assert average_daily_consumption([3, 0, 6], period_days=6) == 1.5


def test_missing_history_and_zero_demand_are_safe():
    assert average_daily_consumption([], period_days=60) == 0
    assert days_until_stockout(0, 0) == inf


def test_stockout_and_reorder_calculations():
    prediction = predict_stockout(15, [2, 3, 4], supplier_lead_time_days=4, safety_stock=10, as_of=date(2026, 1, 1))
    assert prediction.average_daily_demand == 3
    assert prediction.days_until_stockout == 5
    assert prediction.estimated_stockout_date == date(2026, 1, 6)
    assert prediction.reorder_point == 22
    assert prediction.risk_level == "Critical"


def test_reorder_point_and_risk_boundaries():
    assert calculate_reorder_point(2.5, 6, 8) == 23
    assert classify_stock_risk(4, 4) == "Critical"
    assert classify_stock_risk(7, 4) == "High"
    assert classify_stock_risk(12, 4) == "Medium"
    assert classify_stock_risk(30, 4) == "Low"
    assert classify_stock_risk(10, 7, demand_coefficient_of_variation=0.6) == "Critical"


@pytest.mark.parametrize("args", [([-1], None), ([1], -1)])
def test_invalid_consumption_inputs_are_rejected(args):
    with pytest.raises(ValueError):
        average_daily_consumption(*args)


def test_negative_stock_is_rejected():
    with pytest.raises(ValueError):
        days_until_stockout(-1, 1)