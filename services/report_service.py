from dataclasses import asdict, is_dataclass
from datetime import date
from io import BytesIO

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from database.models import Facility, InventoryBatch, Medicine, TransferProposal, ProcurementRecord
from services.analytics_service import (
    get_expiry_analysis,
    get_procurement_recommendations,
    get_stockout_predictions,
    get_transfer_recommendations,
)


REPORT_NAMES = ("Inventory summary", "Stockout predictions", "Expiry risk", "Transfer proposals", "Procurement planning")


def _flatten(items) -> list[dict]:
    return [asdict(item) if is_dataclass(item) else dict(item) for item in items]


def report_dataframe(session: Session, report_name: str, as_of: date | None = None) -> pd.DataFrame:
    today = as_of or date.today()
    if report_name == "Inventory summary":
        statement = (
            select(
                Facility.name.label("facility"),
                Medicine.name.label("medicine"),
                Medicine.category,
                InventoryBatch.batch_number,
                InventoryBatch.available_quantity,
                InventoryBatch.expiry_date,
            )
            .join(Facility, Facility.id == InventoryBatch.facility_id)
            .join(Medicine, Medicine.id == InventoryBatch.medicine_id)
            .order_by(Facility.name, Medicine.name, InventoryBatch.expiry_date)
        )
        rows = [dict(row._mapping) for row in session.execute(statement)]
    elif report_name == "Stockout predictions":
        rows = get_stockout_predictions(session, today)
    elif report_name == "Expiry risk":
        rows = get_expiry_analysis(session, today)
    elif report_name == "Transfer proposals":
        rows = _flatten(get_transfer_recommendations(session, today))
        persisted = list(session.scalars(select(TransferProposal).order_by(TransferProposal.created_at.desc())))
        rows.extend(
            {
                "proposal_id": item.id,
                "donor_facility_id": item.donor_facility_id,
                "recipient_facility_id": item.recipient_facility_id,
                "medicine_id": item.medicine_id,
                "batch_id": item.batch_id,
                "quantity": item.quantity,
                "status": item.status,
                "reason": item.reason,
                "created_at": item.created_at,
            }
            for item in persisted
        )
    elif report_name == "Procurement planning":
        rows = get_procurement_recommendations(session, today)
        rows.extend(
            {
                "proposal_id": item.id,
                "facility": item.facility.name,
                "medicine": item.medicine.name,
                "suggested_purchase_quantity": item.quantity,
                "status": item.status,
                "expected_delivery_date": item.expected_delivery_date,
                "created_at": item.created_at,
            }
            for item in session.scalars(select(ProcurementRecord).order_by(ProcurementRecord.created_at.desc()))
        )
    else:
        raise ValueError("Choose one of the available report types.")

    for row in rows:
        row["report_generated_on"] = today.isoformat()
    return pd.DataFrame(rows)


def csv_bytes(session: Session, report_name: str, as_of: date | None = None) -> bytes:
    frame = report_dataframe(session, report_name, as_of)
    buffer = BytesIO()
    frame.to_csv(buffer, index=False)
    return buffer.getvalue()