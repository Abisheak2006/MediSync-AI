from contextlib import contextmanager
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from core.forecasting import average_daily_consumption
from core.redistribution import donor_surplus, recipient_shortage
from database.models import (
    ConsumptionHistory,
    DecisionEvent,
    Facility,
    FacilityMedicinePolicy,
    InventoryBatch,
    Medicine,
    ProcurementRecord,
    Supplier,
    TransferProposal,
)


ACTIVE_TRANSFER_STATUSES = ("Recommended", "Pending Approval", "Approved")
TRANSFER_STATUSES = ("Recommended", "Pending Approval", "Approved", "Rejected", "Completed")
PROCUREMENT_STATUSES = ("Proposed", "Approved", "Ordered", "Rejected")


@contextmanager
def _atomic(session: Session):
    transaction = session.begin_nested() if session.in_transaction() else session.begin()
    with transaction:
        yield


def save_transfer_recommendations(session: Session, recommendations) -> int:
    created = 0
    with _atomic(session):
        for item in recommendations:
            existing = session.scalar(
                select(TransferProposal.id).where(
                    TransferProposal.donor_facility_id == item.donor_facility_id,
                    TransferProposal.recipient_facility_id == item.recipient_facility_id,
                    TransferProposal.medicine_id == item.medicine_id,
                    TransferProposal.batch_id == item.batch_id,
                    TransferProposal.status.in_(ACTIVE_TRANSFER_STATUSES),
                )
            )
            if existing is not None:
                continue
            session.add(
                TransferProposal(
                    donor_facility_id=item.donor_facility_id,
                    recipient_facility_id=item.recipient_facility_id,
                    medicine_id=item.medicine_id,
                    batch_id=item.batch_id,
                    quantity=item.recommended_quantity,
                    distance_km=item.distance_km,
                    transit_days=item.transit_days,
                    status="Recommended",
                    reason=item.reason,
                )
            )
            created += 1
        session.flush()
    return created


def _average_demand(session: Session, facility_id: int, medicine_id: int, today: date) -> float:
    rows = list(
        session.scalars(
            select(ConsumptionHistory.quantity).where(
                ConsumptionHistory.facility_id == facility_id,
                ConsumptionHistory.medicine_id == medicine_id,
                ConsumptionHistory.consumption_date >= today - date.resolution * 59,
                ConsumptionHistory.consumption_date <= today,
            )
        )
    )
    return average_daily_consumption(rows, period_days=60)


def _usable_stock(session: Session, facility_id: int, medicine_id: int, today: date) -> int:
    return session.scalar(
        select(func.coalesce(func.sum(InventoryBatch.available_quantity), 0)).where(
            InventoryBatch.facility_id == facility_id,
            InventoryBatch.medicine_id == medicine_id,
            InventoryBatch.expiry_date >= today,
        )
    ) or 0


def _validate_transfer_approval(session: Session, proposal: TransferProposal, today: date) -> None:
    batch = session.get(InventoryBatch, proposal.batch_id) if proposal.batch_id is not None else None
    if batch is None or batch.expiry_date <= today or batch.available_quantity < proposal.quantity:
        raise ValueError("The proposed batch is missing, expired, or no longer has enough stock.")
    if batch.medicine_id != proposal.medicine_id or batch.facility_id != proposal.donor_facility_id:
        raise ValueError("The selected batch does not belong to this donor and medicine.")

    donor = session.get(Facility, proposal.donor_facility_id)
    recipient = session.get(Facility, proposal.recipient_facility_id)
    policy = session.scalar(
        select(FacilityMedicinePolicy).where(
            FacilityMedicinePolicy.facility_id == proposal.donor_facility_id,
            FacilityMedicinePolicy.medicine_id == proposal.medicine_id,
        )
    )
    recipient_policy = session.scalar(
        select(FacilityMedicinePolicy).where(
            FacilityMedicinePolicy.facility_id == proposal.recipient_facility_id,
            FacilityMedicinePolicy.medicine_id == proposal.medicine_id,
        )
    )
    if donor is None or recipient is None or policy is None or recipient_policy is None:
        raise ValueError("Both facilities must have an inventory policy for this medicine.")

    approved_donor_commitments = session.scalar(
        select(func.coalesce(func.sum(TransferProposal.quantity), 0)).where(
            TransferProposal.donor_facility_id == donor.id,
            TransferProposal.medicine_id == proposal.medicine_id,
            TransferProposal.status == "Approved",
            TransferProposal.id != proposal.id,
        )
    ) or 0
    approved_recipient_commitments = session.scalar(
        select(func.coalesce(func.sum(TransferProposal.quantity), 0)).where(
            TransferProposal.recipient_facility_id == recipient.id,
            TransferProposal.medicine_id == proposal.medicine_id,
            TransferProposal.status == "Approved",
            TransferProposal.id != proposal.id,
        )
    ) or 0
    already_reserved_batch = session.scalar(
        select(func.coalesce(func.sum(TransferProposal.quantity), 0)).where(
            TransferProposal.batch_id == batch.id,
            TransferProposal.status == "Approved",
            TransferProposal.id != proposal.id,
        )
    ) or 0
    demand = _average_demand(session, donor.id, proposal.medicine_id, today)
    donor_stock = _usable_stock(session, donor.id, proposal.medicine_id, today)
    available_surplus = donor_surplus(
        donor_stock,
        demand,
        policy.supplier.lead_time_days if policy.supplier else 0,
        policy.safety_stock,
        approved_donor_commitments,
    )
    recipient_demand = _average_demand(session, recipient.id, proposal.medicine_id, today)
    recipient_stock = _usable_stock(session, recipient.id, proposal.medicine_id, today)
    recipient_short = recipient_shortage(
        recipient_stock,
        recipient_demand,
        recipient_policy.supplier.lead_time_days if recipient_policy.supplier else 0,
        recipient_policy.safety_stock,
        approved_recipient_commitments,
    )
    recipient_total_stock = session.scalar(
        select(func.coalesce(func.sum(InventoryBatch.available_quantity), 0)).where(
            InventoryBatch.facility_id == recipient.id,
            InventoryBatch.expiry_date >= today,
        )
    ) or 0
    expiry_days = (batch.expiry_date - today).days
    usage_days = proposal.quantity / recipient_demand if recipient_demand > 0 else 0

    if proposal.quantity > available_surplus:
        raise ValueError("Approval would reduce the donor below its safety stock or approved commitments.")
    if proposal.quantity > batch.available_quantity - already_reserved_batch:
        raise ValueError("Another approved proposal has already reserved part of this batch.")
    if proposal.quantity > recipient_short:
        raise ValueError("The proposed transfer exceeds the recipient's current requirement.")
    if proposal.quantity + recipient_total_stock > recipient.storage_capacity:
        raise ValueError("The recipient does not have enough storage capacity for this transfer.")
    if proposal.transit_days + usage_days > expiry_days:
        raise ValueError("The batch is unlikely to be transported and used before expiry.")


def update_transfer_status(session: Session, proposal_id: int, new_status: str, today: date | None = None) -> TransferProposal:
    if new_status not in TRANSFER_STATUSES:
        raise ValueError("Unsupported transfer status.")
    current_date = today or date.today()
    with _atomic(session):
        proposal = session.get(TransferProposal, proposal_id)
        if proposal is None:
            raise ValueError("Transfer proposal was not found.")
        allowed = {
            "Recommended": {"Pending Approval", "Approved", "Rejected"},
            "Pending Approval": {"Approved", "Rejected"},
            "Approved": {"Completed"},
            "Rejected": set(),
            "Completed": set(),
        }
        if new_status not in allowed[proposal.status]:
            raise ValueError(f"Cannot change a {proposal.status.lower()} proposal to {new_status.lower()}.")
        if new_status == "Approved":
            _validate_transfer_approval(session, proposal, current_date)
        elif new_status == "Completed":
            _validate_transfer_approval(session, proposal, current_date)
            batch = session.get(InventoryBatch, proposal.batch_id) if proposal.batch_id is not None else None
            if batch is None or batch.available_quantity < proposal.quantity or batch.expiry_date <= current_date:
                raise ValueError("The approved batch is no longer available for completion.")
            donor = session.get(Facility, proposal.donor_facility_id)
            recipient = session.get(Facility, proposal.recipient_facility_id)
            batch.available_quantity -= proposal.quantity
            received_batch = InventoryBatch(
                facility_id=recipient.id,
                medicine_id=proposal.medicine_id,
                supplier_id=batch.supplier_id,
                batch_number=f"{batch.batch_number}-T{proposal.id}",
                available_quantity=proposal.quantity,
                manufacturing_date=batch.manufacturing_date,
                expiry_date=batch.expiry_date,
            )
            session.add(received_batch)
            session.add(
                DecisionEvent(
                    event_type="Transfer completed",
                    description=(
                        f"Simulated transfer of {proposal.quantity} units of {proposal.medicine.name} "
                        f"from {donor.name} to {recipient.name}; no physical transfer is asserted."
                    ),
                    reference_id=proposal.id,
                )
            )
        proposal.status = new_status
        session.flush()
    return proposal


def create_procurement_proposal(
    session: Session,
    facility_id: int,
    medicine_id: int,
    quantity: int,
    expected_delivery_date: date | None = None,
) -> ProcurementRecord:
    if quantity <= 0:
        raise ValueError("Procurement quantity must be greater than zero.")
    if session.get(Facility, facility_id) is None or session.get(Medicine, medicine_id) is None:
        raise ValueError("Select a valid facility.")
    if session.execute(
        select(FacilityMedicinePolicy.id).where(
            FacilityMedicinePolicy.facility_id == facility_id,
            FacilityMedicinePolicy.medicine_id == medicine_id,
        )
    ).first() is None:
        raise ValueError("Select a medicine tracked by this facility.")
    if expected_delivery_date is not None and expected_delivery_date < date.today():
        raise ValueError("Expected delivery date cannot be in the past.")
    record = ProcurementRecord(
        facility_id=facility_id,
        medicine_id=medicine_id,
        quantity=quantity,
        status="Proposed",
        expected_delivery_date=expected_delivery_date,
    )
    session.add(record)
    session.flush()
    return record


def update_procurement_status(session: Session, record_id: int, new_status: str) -> ProcurementRecord:
    if new_status not in PROCUREMENT_STATUSES:
        raise ValueError("Unsupported procurement status.")
    record = session.get(ProcurementRecord, record_id)
    if record is None:
        raise ValueError("Procurement proposal was not found.")
    allowed = {"Proposed": {"Approved", "Rejected"}, "Approved": {"Ordered", "Rejected"}, "Ordered": set(), "Rejected": set()}
    if new_status not in allowed[record.status]:
        raise ValueError(f"Cannot change a {record.status.lower()} procurement proposal to {new_status.lower()}.")
    record.status = new_status
    session.flush()
    return record