from dataclasses import dataclass
from math import ceil


@dataclass(frozen=True)
class ProcurementRecommendation:
    current_usable_stock: int
    average_daily_demand: float
    supplier_lead_time_days: int
    reorder_point: float
    projected_available_at_delivery: float
    target_stock: float
    suggested_purchase_quantity: int
    urgency: str
    explanation: str


def calculate_procurement(
    current_usable_stock: int,
    average_daily_demand: float,
    supplier_lead_time_days: int,
    safety_stock: int,
    target_coverage_days: int = 30,
    approved_incoming_transfers: int = 0,
    approved_outgoing_commitments: int = 0,
    incoming_procurement: int = 0,
) -> ProcurementRecommendation:
    values = (
        current_usable_stock,
        average_daily_demand,
        supplier_lead_time_days,
        safety_stock,
        target_coverage_days,
        approved_incoming_transfers,
        approved_outgoing_commitments,
        incoming_procurement,
    )
    if any(value < 0 for value in values):
        raise ValueError("Procurement inputs cannot be negative.")

    reorder_point = average_daily_demand * supplier_lead_time_days + safety_stock
    projected_at_delivery = max(
        0.0,
        current_usable_stock
        - average_daily_demand * supplier_lead_time_days
        + approved_incoming_transfers
        - approved_outgoing_commitments
        + incoming_procurement,
    )
    target_stock = average_daily_demand * target_coverage_days + safety_stock
    quantity = max(0, ceil(target_stock - projected_at_delivery))
    if quantity == 0:
        urgency = "None"
    elif current_usable_stock <= reorder_point:
        urgency = "Urgent" if current_usable_stock <= average_daily_demand * supplier_lead_time_days else "Review"
    else:
        urgency = "Planned" if quantity else "None"

    explanation = (
        f"Projected usable stock at delivery is {projected_at_delivery:.1f} units; "
        f"the target is {target_stock:.1f} units for {target_coverage_days} days of coverage plus safety stock."
    )
    if approved_incoming_transfers:
        explanation += f" Includes {approved_incoming_transfers} approved incoming transfer units."
    if approved_outgoing_commitments:
        explanation += f" Reserves {approved_outgoing_commitments} approved outgoing units."
    if incoming_procurement:
        explanation += f" Includes {incoming_procurement} existing incoming procurement units."

    return ProcurementRecommendation(
        current_usable_stock=current_usable_stock,
        average_daily_demand=average_daily_demand,
        supplier_lead_time_days=supplier_lead_time_days,
        reorder_point=reorder_point,
        projected_available_at_delivery=projected_at_delivery,
        target_stock=target_stock,
        suggested_purchase_quantity=quantity,
        urgency=urgency,
        explanation=explanation,
    )