from dataclasses import dataclass
from datetime import date
from typing import Iterable


@dataclass(frozen=True)
class BatchExpiry:
    batch_id: int | str
    quantity: int
    expiry_date: date


@dataclass(frozen=True)
class ExpiryResult:
    batch_id: int | str
    quantity: int
    expiry_date: date
    days_to_expiry: int
    status: str
    estimated_consumed_before_expiry: int
    estimated_at_risk_quantity: int


def fefo_order(batches: Iterable[BatchExpiry]) -> list[BatchExpiry]:
    return sorted(batches, key=lambda batch: (batch.expiry_date, str(batch.batch_id)))


def classify_expiry(days_to_expiry: int) -> str:
    if days_to_expiry < 0:
        return "Expired"
    if days_to_expiry <= 7:
        return "Within 7 days"
    if days_to_expiry <= 15:
        return "Within 15 days"
    if days_to_expiry <= 30:
        return "Within 30 days"
    if days_to_expiry <= 60:
        return "Within 60 days"
    return "More than 60 days"


def analyze_batch_expiry(
    batches: Iterable[BatchExpiry],
    average_daily_demand: float,
    as_of: date | None = None,
) -> list[ExpiryResult]:
    if average_daily_demand < 0:
        raise ValueError("Average daily demand cannot be negative.")
    today = as_of or date.today()
    ordered = fefo_order(batches)
    results: list[ExpiryResult] = []
    estimated_consumed_from_prior_batches = 0

    for batch in ordered:
        if batch.quantity < 0:
            raise ValueError("Batch quantity cannot be negative.")
        days = (batch.expiry_date - today).days
        if days < 0:
            consumed = 0
        else:
            cumulative_demand = int(average_daily_demand * days)
            consumed = min(batch.quantity, max(0, cumulative_demand - estimated_consumed_from_prior_batches))
            estimated_consumed_from_prior_batches += consumed
        results.append(
            ExpiryResult(
                batch_id=batch.batch_id,
                quantity=batch.quantity,
                expiry_date=batch.expiry_date,
                days_to_expiry=days,
                status=classify_expiry(days),
                estimated_consumed_before_expiry=consumed,
                estimated_at_risk_quantity=max(0, batch.quantity - consumed),
            )
        )
    return results