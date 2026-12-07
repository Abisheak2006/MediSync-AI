from collections import defaultdict
from datetime import date, timedelta
from math import ceil

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.expiry_analysis import BatchExpiry, analyze_batch_expiry
from core.forecasting import predict_stockout
from core.procurement import calculate_procurement
from core.redistribution import FacilityStock, TransferBatch, recommend_transfers
from database.models import (
    ConsumptionHistory,
    Facility,
    FacilityMedicinePolicy,
    InventoryBatch,
    Medicine,
    ProcurementRecord,
    Supplier,
    TransferProposal,
)


def _policy_rows(session: Session):
    statement = (
        select(FacilityMedicinePolicy, Facility, Medicine, Supplier)
        .join(Facility, Facility.id == FacilityMedicinePolicy.facility_id)
        .join(Medicine, Medicine.id == FacilityMedicinePolicy.medicine_id)
        .outerjoin(Supplier, Supplier.id == FacilityMedicinePolicy.supplier_id)
        .order_by(Facility.name, Medicine.name)
    )
    return session.execute(statement).all()


def _histories(session: Session, as_of: date, history_days: int) -> dict[tuple[int, int], list[float]]:
    start = as_of - timedelta(days=history_days - 1)
    result: dict[tuple[int, int], list[float]] = defaultdict(lambda: [0.0] * history_days)
    rows = session.scalars(
        select(ConsumptionHistory).where(
            ConsumptionHistory.consumption_date >= start,
            ConsumptionHistory.consumption_date <= as_of,
        )
    )
    for row in rows:
        index = (row.consumption_date - start).days
        result[(row.facility_id, row.medicine_id)][index] += row.quantity
    return result


def _batch_rows(session: Session, as_of: date) -> dict[tuple[int, int], list[InventoryBatch]]:
    grouped: dict[tuple[int, int], list[InventoryBatch]] = defaultdict(list)
    rows = session.scalars(select(InventoryBatch).order_by(InventoryBatch.expiry_date, InventoryBatch.id))
    for batch in rows:
        grouped[(batch.facility_id, batch.medicine_id)].append(batch)
    return grouped


def _active_commitments(session: Session, status: str, as_of: date) -> tuple[dict[tuple[int, int], int], dict[tuple[int, int], int]]:
    incoming: dict[tuple[int, int], int] = defaultdict(int)
    outgoing: dict[tuple[int, int], int] = defaultdict(int)
    statement = select(TransferProposal).where(TransferProposal.status == status)
    for proposal in session.scalars(statement):
        outgoing[(proposal.donor_facility_id, proposal.medicine_id)] += proposal.quantity
        incoming[(proposal.recipient_facility_id, proposal.medicine_id)] += proposal.quantity
    return incoming, outgoing


def get_stockout_predictions(
    session: Session,
    as_of: date | None = None,
    history_days: int = 60,
) -> list[dict]:
    today = as_of or date.today()
    histories = _histories(session, today, history_days)
    batches_by_pair = _batch_rows(session, today)
    predictions: list[dict] = []
    for policy, facility, medicine, supplier in _policy_rows(session):
        batches = batches_by_pair.get((facility.id, medicine.id), [])
        usable_stock = sum(batch.available_quantity for batch in batches if batch.expiry_date >= today)
        history = histories.get((facility.id, medicine.id), [0.0] * history_days)
        forecast = predict_stockout(
            usable_stock=usable_stock,
            daily_consumption=history,
            supplier_lead_time_days=supplier.lead_time_days if supplier else 0,
            safety_stock=policy.safety_stock,
            as_of=today,
            period_days=history_days,
        )
        predictions.append(
            {
                "facility_id": facility.id,
                "facility": facility.name,
                "medicine_id": medicine.id,
                "medicine": medicine.name,
                "category": medicine.category,
                "unit": medicine.unit,
                "usable_stock": usable_stock,
                "average_daily_demand": forecast.average_daily_demand,
                "demand_std_dev": forecast.demand_std_dev,
                "lead_time_days": supplier.lead_time_days if supplier else 0,
                "safety_stock": policy.safety_stock,
                "reorder_point": forecast.reorder_point,
                "days_remaining": forecast.days_until_stockout,
                "stockout_date": forecast.estimated_stockout_date,
                "risk_level": forecast.risk_level,
                "recommended_action": forecast.recommended_action,
                "forecast_basis": "60-day moving-average baseline" if any(history) else "Insufficient history; no-demand fallback",
                "history": history,
            }
        )
    return predictions


def get_expiry_analysis(session: Session, as_of: date | None = None, history_days: int = 60) -> list[dict]:
    today = as_of or date.today()
    histories = _histories(session, today, history_days)
    batches_by_pair = _batch_rows(session, today)
    result: list[dict] = []
    for policy, facility, medicine, _supplier in _policy_rows(session):
        demand = sum(histories.get((facility.id, medicine.id), [])) / history_days
        batches = batches_by_pair.get((facility.id, medicine.id), [])
        analysis = analyze_batch_expiry(
            [BatchExpiry(batch.id, batch.available_quantity, batch.expiry_date) for batch in batches],
            demand,
            today,
        )
        for batch, batch_analysis in zip(batches, analysis):
            result.append(
                {
                    "batch_id": batch.id,
                    "batch_number": batch.batch_number,
                    "facility_id": facility.id,
                    "facility": facility.name,
                    "medicine_id": medicine.id,
                    "medicine": medicine.name,
                    "quantity": batch_analysis.quantity,
                    "expiry_date": batch_analysis.expiry_date,
                    "days_to_expiry": batch_analysis.days_to_expiry,
                    "status": batch_analysis.status,
                    "estimated_consumed": batch_analysis.estimated_consumed_before_expiry,
                    "at_risk_quantity": batch_analysis.estimated_at_risk_quantity,
                    "average_daily_demand": demand,
                    "is_usable": batch.expiry_date >= today,
                }
            )
    return result


def get_transfer_recommendations(
    session: Session,
    as_of: date | None = None,
    max_distance_km: float = 300,
    transport_capacity: int | None = None,
):
    today = as_of or date.today()
    histories = _histories(session, today, 60)
    batches_by_pair = _batch_rows(session, today)
    incoming, outgoing = _active_commitments(session, "Approved", today)
    facilities = list(session.scalars(select(Facility)))
    total_stock_by_facility: dict[int, int] = defaultdict(int)
    for batches in batches_by_pair.values():
        for batch in batches:
            if batch.expiry_date >= today:
                total_stock_by_facility[batch.facility_id] += batch.available_quantity

    input_rows: list[FacilityStock] = []
    for policy, facility, medicine, supplier in _policy_rows(session):
        batches = batches_by_pair.get((facility.id, medicine.id), [])
        eligible = tuple(
            TransferBatch(batch.id, batch.batch_number, batch.available_quantity, batch.expiry_date)
            for batch in batches
            if batch.expiry_date >= today and batch.available_quantity > 0
        )
        stock = sum(batch.quantity for batch in eligible)
        history = histories.get((facility.id, medicine.id), [0.0] * 60)
        input_rows.append(
            FacilityStock(
                facility_id=facility.id,
                facility_name=facility.name,
                latitude=facility.latitude,
                longitude=facility.longitude,
                transport_speed_kmh=facility.transport_speed_kmh,
                storage_capacity_remaining=max(0, facility.storage_capacity - total_stock_by_facility[facility.id]),
                medicine_id=medicine.id,
                medicine_name=medicine.name,
                usable_stock=stock,
                average_daily_demand=sum(history) / 60,
                supplier_lead_time_days=supplier.lead_time_days if supplier else 0,
                safety_stock=policy.safety_stock,
                batches=eligible,
                approved_incoming=incoming[(facility.id, medicine.id)],
                approved_outgoing=outgoing[(facility.id, medicine.id)],
            )
        )
    return recommend_transfers(input_rows, today, max_distance_km, transport_capacity)


def get_procurement_recommendations(session: Session, as_of: date | None = None, target_coverage_days: int = 30) -> list[dict]:
    today = as_of or date.today()
    histories = _histories(session, today, 60)
    batches_by_pair = _batch_rows(session, today)
    incoming_transfers, outgoing_transfers = _active_commitments(session, "Approved", today)
    incoming_procurement: dict[tuple[int, int], int] = defaultdict(int)
    for record in session.scalars(
        select(ProcurementRecord).where(ProcurementRecord.status.in_(["Approved", "Ordered"]))
    ):
        if record.expected_delivery_date is None or record.expected_delivery_date >= today:
            incoming_procurement[(record.facility_id, record.medicine_id)] += record.quantity

    recommendations: list[dict] = []
    for policy, facility, medicine, supplier in _policy_rows(session):
        batches = batches_by_pair.get((facility.id, medicine.id), [])
        usable_stock = sum(batch.available_quantity for batch in batches if batch.expiry_date >= today)
        average_demand = sum(histories.get((facility.id, medicine.id), [])) / 60
        lead_time = supplier.lead_time_days if supplier else 0
        calc = calculate_procurement(
            current_usable_stock=usable_stock,
            average_daily_demand=average_demand,
            supplier_lead_time_days=lead_time,
            safety_stock=policy.safety_stock,
            target_coverage_days=target_coverage_days,
            approved_incoming_transfers=incoming_transfers[(facility.id, medicine.id)],
            approved_outgoing_commitments=outgoing_transfers[(facility.id, medicine.id)],
            incoming_procurement=incoming_procurement[(facility.id, medicine.id)],
        )
        recommendations.append(
            {
                "facility_id": facility.id,
                "facility": facility.name,
                "medicine_id": medicine.id,
                "medicine": medicine.name,
                "category": medicine.category,
                "unit": medicine.unit,
                "current_usable_stock": usable_stock,
                "average_daily_demand": average_demand,
                "supplier_lead_time_days": lead_time,
                "safety_stock": policy.safety_stock,
                "reorder_point": calc.reorder_point,
                "projected_available_at_delivery": calc.projected_available_at_delivery,
                "suggested_purchase_quantity": calc.suggested_purchase_quantity,
                "urgency": calc.urgency,
                "explanation": calc.explanation,
            }
        )
    return recommendations


def inventory_summary(session: Session, as_of: date | None = None) -> dict:
    today = as_of or date.today()
    facility_count = session.scalar(select(func.count()).select_from(Facility)) or 0
    medicine_count = session.scalar(select(func.count()).select_from(Medicine)) or 0
    predictions = get_stockout_predictions(session, today)
    expiry = get_expiry_analysis(session, today)
    transfers = get_transfer_recommendations(session, today)
    pending = session.scalar(
        select(func.count()).select_from(TransferProposal).where(
            TransferProposal.status.in_(["Recommended", "Pending Approval"])
        )
    ) or 0
    total_units = sum(batch.available_quantity for batch in session.scalars(select(InventoryBatch).where(InventoryBatch.expiry_date >= today)))
    risk_count = sum(row["risk_level"] == "Critical" for row in predictions)
    near_expiry_count = sum(0 <= row["days_to_expiry"] <= 30 for row in expiry)
    expiry_wastage_risk = sum(row["at_risk_quantity"] for row in expiry if row["is_usable"] and row["days_to_expiry"] <= 60)
    return {
        "facility_count": facility_count,
        "medicine_count": medicine_count,
        "total_units": total_units,
        "critical_risk_count": risk_count,
        "near_expiry_batch_count": near_expiry_count,
        "redistribution_opportunities": len(transfers),
        "pending_transfer_count": pending,
        "estimated_wastage_units": expiry_wastage_risk,
        "predictions": predictions,
        "expiry": expiry,
        "transfers": transfers,
    }