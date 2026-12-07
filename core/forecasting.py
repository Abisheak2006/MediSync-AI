from dataclasses import dataclass
from datetime import date, timedelta
from math import ceil, inf
from statistics import mean, pstdev
from typing import Iterable


@dataclass(frozen=True)
class StockoutForecast:
    average_daily_demand: float
    demand_std_dev: float
    usable_stock: float
    days_until_stockout: float
    estimated_stockout_date: date | None
    reorder_point: float
    risk_level: str
    recommended_action: str


def average_daily_consumption(consumption: Iterable[float], period_days: int | None = None) -> float:
    """Return mean daily use, accounting for days with no recorded consumption."""
    values = [float(value) for value in consumption]
    if any(value < 0 for value in values):
        raise ValueError("Consumption values cannot be negative.")
    days = period_days if period_days is not None else len(values)
    if days < 0:
        raise ValueError("The historical period cannot be negative.")
    if days == 0:
        return 0.0
    return sum(values) / days


def days_until_stockout(usable_stock: float, average_daily_demand: float) -> float:
    if usable_stock < 0 or average_daily_demand < 0:
        raise ValueError("Stock and demand cannot be negative.")
    if average_daily_demand == 0:
        return inf
    return usable_stock / average_daily_demand


def calculate_reorder_point(average_daily_demand: float, supplier_lead_time_days: int, safety_stock: float) -> float:
    if average_daily_demand < 0 or supplier_lead_time_days < 0 or safety_stock < 0:
        raise ValueError("Demand, lead time, and safety stock cannot be negative.")
    return average_daily_demand * supplier_lead_time_days + safety_stock


def classify_stock_risk(
    days_remaining: float,
    supplier_lead_time_days: int,
    demand_coefficient_of_variation: float = 0.0,
) -> str:
    if supplier_lead_time_days < 0 or demand_coefficient_of_variation < 0:
        raise ValueError("Supplier lead time and demand variability cannot be negative.")
    conservative_days_remaining = days_remaining / (1 + demand_coefficient_of_variation)
    if conservative_days_remaining <= supplier_lead_time_days:
        return "Critical"
    if conservative_days_remaining <= supplier_lead_time_days + 3:
        return "High"
    if conservative_days_remaining <= max(14, supplier_lead_time_days + 7):
        return "Medium"
    return "Low"


def predict_stockout(
    usable_stock: float,
    daily_consumption: Iterable[float],
    supplier_lead_time_days: int,
    safety_stock: float,
    as_of: date | None = None,
    period_days: int | None = None,
) -> StockoutForecast:
    values = [float(value) for value in daily_consumption]
    average = average_daily_consumption(values, period_days)
    deviation = pstdev(values) if len(values) > 1 else 0.0
    days_remaining = days_until_stockout(usable_stock, average)
    estimated_date = None if days_remaining == inf else (as_of or date.today()) + timedelta(days=ceil(days_remaining))
    variability_ratio = deviation / average if average > 0 else 0.0
    risk = classify_stock_risk(days_remaining, supplier_lead_time_days, variability_ratio)
    reorder = calculate_reorder_point(average, supplier_lead_time_days, safety_stock)

    if average == 0:
        action = "No purchase indicated by recorded demand; verify that consumption history is complete."
    elif usable_stock <= reorder:
        action = "Review safe redistribution options immediately, then prepare a procurement proposal."
    else:
        action = "Monitor demand and maintain the current safety-stock buffer."

    return StockoutForecast(
        average_daily_demand=average,
        demand_std_dev=deviation,
        usable_stock=usable_stock,
        days_until_stockout=days_remaining,
        estimated_stockout_date=estimated_date,
        reorder_point=reorder,
        risk_level=risk,
        recommended_action=action,
    )