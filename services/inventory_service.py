from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from database.models import ConsumptionHistory, Facility, InventoryBatch, Medicine


def add_inventory_batch(
    session: Session,
    facility_id: int,
    medicine_id: int,
    batch_number: str,
    quantity: int,
    manufacturing_date: date,
    expiry_date: date,
    supplier_id: int | None = None,
) -> InventoryBatch:
    if not batch_number.strip():
        raise ValueError("A batch number is required.")
    if quantity <= 0:
        raise ValueError("Incoming batch quantity must be greater than zero.")
    if manufacturing_date >= expiry_date:
        raise ValueError("Expiry date must be after the manufacturing date.")
    if manufacturing_date > date.today():
        raise ValueError("Manufacturing date cannot be in the future.")
    if expiry_date <= date.today():
        raise ValueError("Expired medicine cannot be added as available inventory.")
    if session.get(Facility, facility_id) is None or session.get(Medicine, medicine_id) is None:
        raise ValueError("Select an existing facility and medicine.")

    batch = InventoryBatch(
        facility_id=facility_id,
        medicine_id=medicine_id,
        supplier_id=supplier_id,
        batch_number=batch_number.strip(),
        available_quantity=quantity,
        manufacturing_date=manufacturing_date,
        expiry_date=expiry_date,
    )
    session.add(batch)
    session.flush()
    return batch


def adjust_batch_quantity(session: Session, batch_id: int, new_quantity: int) -> InventoryBatch:
    if new_quantity < 0:
        raise ValueError("Inventory quantity cannot be negative.")
    batch = session.get(InventoryBatch, batch_id)
    if batch is None:
        raise ValueError("Inventory batch was not found.")
    batch.available_quantity = new_quantity
    session.flush()
    return batch


def update_medicine_details(
    session: Session,
    medicine_id: int,
    generic_name: str,
    category: str,
    unit: str,
) -> Medicine:
    if not generic_name.strip() or not category.strip() or not unit.strip():
        raise ValueError("Generic name, category, and stock unit are required.")
    medicine = session.get(Medicine, medicine_id)
    if medicine is None:
        raise ValueError("Medicine was not found.")
    medicine.generic_name = generic_name.strip()
    medicine.category = category.strip()
    medicine.unit = unit.strip()
    session.flush()
    return medicine


def record_consumption(
    session: Session,
    facility_id: int,
    medicine_id: int,
    quantity: int,
    consumed_on: date | None = None,
) -> list[InventoryBatch]:
    if quantity <= 0:
        raise ValueError("Consumption quantity must be greater than zero.")
    consumption_date = consumed_on or date.today()
    if consumption_date > date.today():
        raise ValueError("Consumption date cannot be in the future.")
    batches = list(
        session.scalars(
            select(InventoryBatch)
            .where(
                InventoryBatch.facility_id == facility_id,
                InventoryBatch.medicine_id == medicine_id,
                InventoryBatch.expiry_date >= consumption_date,
                InventoryBatch.available_quantity > 0,
            )
            .order_by(InventoryBatch.expiry_date, InventoryBatch.id)
        )
    )
    if sum(batch.available_quantity for batch in batches) < quantity:
        raise ValueError("Not enough unexpired stock is available to record this consumption.")

    remaining = quantity
    updated: list[InventoryBatch] = []
    for batch in batches:
        used = min(remaining, batch.available_quantity)
        if used:
            batch.available_quantity -= used
            updated.append(batch)
            remaining -= used
        if remaining == 0:
            break

    history = session.scalar(
        select(ConsumptionHistory).where(
            ConsumptionHistory.facility_id == facility_id,
            ConsumptionHistory.medicine_id == medicine_id,
            ConsumptionHistory.consumption_date == consumption_date,
        )
    )
    if history is None:
        history = ConsumptionHistory(
            facility_id=facility_id,
            medicine_id=medicine_id,
            consumption_date=consumption_date,
            quantity=quantity,
        )
        session.add(history)
    else:
        history.quantity += quantity
    session.flush()
    return updated


def delete_facility(session: Session, facility_id: int) -> None:
    from sqlalchemy import select

    from database.models import ProcurementRecord, TransferProposal

    facility = session.get(Facility, facility_id)
    if facility is None:
        raise ValueError("Facility was not found.")
    has_procurement = session.scalar(
        select(ProcurementRecord.id).where(ProcurementRecord.facility_id == facility_id).limit(1)
    )
    has_transfer = session.scalar(
        select(TransferProposal.id).where(
            (TransferProposal.donor_facility_id == facility_id)
            | (TransferProposal.recipient_facility_id == facility_id)
        ).limit(1)
    )
    if has_procurement or has_transfer:
        raise ValueError("This facility has procurement or transfer history and cannot be deleted from the demo database.")
    session.delete(facility)
    session.flush()