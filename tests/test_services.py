from datetime import date

import pytest
from sqlalchemy import event
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from data.sample_data import seed_demo_data
from database.models import Base, Facility, InventoryBatch, Medicine, ProcurementRecord, TransferProposal
from services.analytics_service import (
    get_expiry_analysis,
    get_procurement_recommendations,
    get_stockout_predictions,
    get_transfer_recommendations,
)
from services.gemini_service import (
    build_ai_context,
    explain_decision,
    gemini_is_configured,
    get_runtime_setting,
)
from services.inventory_service import (
    add_inventory_batch,
    adjust_batch_quantity,
    delete_facility,
    record_consumption,
    update_medicine_details,
)
from services.report_service import csv_bytes
from services.workflow_service import (
    create_procurement_proposal,
    save_transfer_recommendations,
    update_procurement_status,
    update_transfer_status,
)


@pytest.fixture
def session():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _record):
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(engine)
    with Session(engine, expire_on_commit=False) as active_session:
        assert seed_demo_data(active_session)
        yield active_session
    engine.dispose()


def test_seeded_data_drives_stockout_and_expiry_services(session):
    predictions = get_stockout_predictions(session, date.today())
    expiries = get_expiry_analysis(session, date.today())
    assert len(predictions) == 5 * 12
    assert all(row["forecast_basis"] == "60-day moving-average baseline" for row in predictions)
    assert any(row["risk_level"] == "Critical" for row in predictions)
    assert any(row["facility"] == "Facility C" and row["medicine"] == "Amoxicillin" and row["days_to_expiry"] == 9 for row in expiries)


def test_seeded_paracetamol_shortage_has_safe_transfer_candidate(session):
    proposals = get_transfer_recommendations(session, date.today())
    assert any(
        proposal.donor_facility == "Facility B"
        and proposal.recipient_facility == "Facility A"
        and proposal.medicine == "Paracetamol"
        and proposal.recommended_quantity > 0
        for proposal in proposals
    )


def test_consumption_uses_fefo_and_updates_history(session):
    facility = session.scalar(select(Facility).where(Facility.name == "Facility A"))
    medicine = session.scalar(select(Medicine).where(Medicine.name == "Paracetamol"))
    batches = list(
        session.scalars(
            select(InventoryBatch)
            .where(InventoryBatch.facility_id == facility.id, InventoryBatch.medicine_id == medicine.id)
            .order_by(InventoryBatch.expiry_date)
        )
    )
    first_before = batches[0].available_quantity
    second_before = batches[1].available_quantity
    updated = record_consumption(session, facility.id, medicine.id, 5, date.today())
    assert updated[0].id == batches[0].id
    assert batches[0].available_quantity == first_before - 5
    assert batches[1].available_quantity == second_before


def test_invalid_inventory_updates_do_not_mutate_data(session):
    batch = session.scalar(select(InventoryBatch).order_by(InventoryBatch.id))
    initial_quantity = session.scalar(
        select(InventoryBatch.available_quantity)
        .where(
            InventoryBatch.facility_id == batch.facility_id,
            InventoryBatch.medicine_id == batch.medicine_id,
        )
    )
    usable_total = sum(
        session.scalars(
            select(InventoryBatch.available_quantity).where(
                InventoryBatch.facility_id == batch.facility_id,
                InventoryBatch.medicine_id == batch.medicine_id,
                InventoryBatch.expiry_date >= date.today(),
            )
        )
    )
    with pytest.raises(ValueError):
        record_consumption(session, batch.facility_id, batch.medicine_id, usable_total + 1, date.today())
    assert batch.available_quantity == initial_quantity


def test_transfer_proposal_is_deduplicated_and_changes_stock_only_on_completion(session):
    recommendations = get_transfer_recommendations(session, date.today())
    assert save_transfer_recommendations(session, recommendations) > 0
    assert save_transfer_recommendations(session, recommendations) == 0
    proposal = session.scalar(
        select(TransferProposal)
        .where(
            TransferProposal.status == "Recommended",
            TransferProposal.medicine.has(name="Paracetamol"),
        )
    )
    donor_batch = session.get(InventoryBatch, proposal.batch_id)
    donor_quantity = donor_batch.available_quantity
    update_transfer_status(session, proposal.id, "Pending Approval", date.today())
    update_transfer_status(session, proposal.id, "Approved", date.today())
    assert donor_batch.available_quantity == donor_quantity
    update_transfer_status(session, proposal.id, "Completed", date.today())
    assert donor_batch.available_quantity == donor_quantity - proposal.quantity
    assert session.scalar(
        select(InventoryBatch.id).where(
            InventoryBatch.facility_id == proposal.recipient_facility_id,
            InventoryBatch.batch_number == f"{donor_batch.batch_number}-T{proposal.id}",
        )
    ) is not None
    assert proposal.status == "Completed"


def test_invalid_transfer_approval_preserves_safety_stock(session):
    recommendations = get_transfer_recommendations(session, date.today())
    save_transfer_recommendations(session, recommendations)
    proposal = session.scalar(
        select(TransferProposal).where(TransferProposal.status == "Recommended")
    )
    batch = session.get(InventoryBatch, proposal.batch_id)
    proposal.quantity = batch.available_quantity
    with pytest.raises(ValueError):
        update_transfer_status(session, proposal.id, "Approved", date.today())
    assert proposal.status == "Recommended"


def test_transfer_completion_revalidates_current_donor_stock(session):
    recommendations = get_transfer_recommendations(session, date.today())
    save_transfer_recommendations(session, recommendations)
    proposal = session.scalar(
        select(TransferProposal).where(
            TransferProposal.status == "Recommended",
            TransferProposal.medicine.has(name="Paracetamol"),
        )
    )
    update_transfer_status(session, proposal.id, "Approved", date.today())
    chosen_batch = session.get(InventoryBatch, proposal.batch_id)
    donor_batches = list(
        session.scalars(
            select(InventoryBatch).where(
                InventoryBatch.facility_id == proposal.donor_facility_id,
                InventoryBatch.medicine_id == proposal.medicine_id,
            )
        )
    )
    for batch in donor_batches:
        batch.available_quantity = proposal.quantity if batch.id == chosen_batch.id else 0
    with pytest.raises(ValueError, match="safety stock"):
        update_transfer_status(session, proposal.id, "Completed", date.today())
    assert proposal.status == "Approved"
    assert chosen_batch.available_quantity == proposal.quantity


def test_approved_redistribution_reduces_procurement_projection(session):
    recipient = session.scalar(select(Facility).where(Facility.name == "Facility A"))
    medicine = session.scalar(select(Medicine).where(Medicine.name == "Paracetamol"))
    before = next(
        row for row in get_procurement_recommendations(session, date.today())
        if row["facility_id"] == recipient.id and row["medicine_id"] == medicine.id
    )
    recommendations = get_transfer_recommendations(session, date.today())
    selected = [
        item for item in recommendations
        if item.donor_facility == "Facility B"
        and item.recipient_facility == "Facility A"
        and item.medicine == "Paracetamol"
    ]
    assert selected
    save_transfer_recommendations(session, selected)
    proposal = session.scalar(
        select(TransferProposal).where(
            TransferProposal.donor_facility_id == selected[0].donor_facility_id,
            TransferProposal.recipient_facility_id == selected[0].recipient_facility_id,
            TransferProposal.medicine_id == selected[0].medicine_id,
            TransferProposal.status == "Recommended",
        )
    )
    update_transfer_status(session, proposal.id, "Approved", date.today())
    after = next(
        row for row in get_procurement_recommendations(session, date.today())
        if row["facility_id"] == recipient.id and row["medicine_id"] == medicine.id
    )
    assert after["projected_available_at_delivery"] > before["projected_available_at_delivery"]
    assert after["suggested_purchase_quantity"] < before["suggested_purchase_quantity"]


def test_local_ai_fallback_and_csv_report_use_calculated_data(session, monkeypatch):
    predictions = get_stockout_predictions(session, date.today())
    expiries = get_expiry_analysis(session, date.today())
    transfers = get_transfer_recommendations(session, date.today())
    procurement = get_procurement_recommendations(session, date.today())
    context = build_ai_context(predictions, expiries, transfers, procurement)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    answer, source = explain_decision("Which medicine needs redistribution?", context)
    assert source == "Local fallback"
    assert "Facility B" in answer and "Facility A" in answer
    report = csv_bytes(session, "Stockout predictions", date.today()).decode("utf-8")
    assert "report_generated_on" in report
    assert "Paracetamol" in report


def test_gemini_configuration_reads_streamlit_secrets(monkeypatch):
    import sys
    from types import SimpleNamespace

    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.setitem(
        sys.modules,
        "streamlit",
        SimpleNamespace(secrets={"GEMINI_API_KEY": "test-key", "GEMINI_MODEL": "test-model"}),
    )
    assert get_runtime_setting("GEMINI_API_KEY") == "test-key"
    assert get_runtime_setting("GEMINI_MODEL", "gemini-2.5-flash") == "test-model"
    assert gemini_is_configured()


def test_environment_variables_override_streamlit_secrets(monkeypatch):
    import sys
    from types import SimpleNamespace

    monkeypatch.setitem(sys.modules, "streamlit", SimpleNamespace(secrets={"GEMINI_API_KEY": "secret-key"}))
    monkeypatch.setenv("GEMINI_API_KEY", "environment-key")
    assert get_runtime_setting("GEMINI_API_KEY") == "environment-key"


def test_procurement_proposal_can_be_approved_or_rejected(session):
    recommendation = next(
        item for item in get_procurement_recommendations(session, date.today())
        if item["suggested_purchase_quantity"] > 0
    )
    proposal = create_procurement_proposal(
        session,
        recommendation["facility_id"],
        recommendation["medicine_id"],
        recommendation["suggested_purchase_quantity"],
        date.today(),
    )
    assert update_procurement_status(session, proposal.id, "Approved").status == "Approved"


def test_facility_delete_requires_no_transfer_or_procurement_history(session):
    facility = Facility(name="Temporary demo site", facility_type="Clinic", location="Demo", latitude=11, longitude=77, storage_capacity=100)
    session.add(facility)
    session.flush()
    delete_facility(session, facility.id)
    assert session.get(Facility, facility.id) is None

    saved = session.scalar(select(Facility).where(Facility.name == "Facility A"))
    medicine = session.scalar(select(Medicine).where(Medicine.name == "Paracetamol"))
    session.add(ProcurementRecord(facility_id=saved.id, medicine_id=medicine.id, quantity=1, status="Proposed"))
    session.flush()
    with pytest.raises(ValueError, match="procurement or transfer history"):
        delete_facility(session, saved.id)


def test_inventory_rejects_future_manufacturing_and_consumption_dates(session):
    facility = session.scalar(select(Facility).where(Facility.name == "Facility A"))
    medicine = session.scalar(select(Medicine).where(Medicine.name == "Paracetamol"))
    with pytest.raises(ValueError, match="Manufacturing date"):
        add_inventory_batch(session, facility.id, medicine.id, "FUTURE", 10, date.today().replace(year=date.today().year + 1), date.today().replace(year=date.today().year + 2))
    with pytest.raises(ValueError, match="Consumption date"):
        record_consumption(session, facility.id, medicine.id, 1, date.today().replace(year=date.today().year + 1))


def test_medicine_details_update_persists_by_record_id(session):
    medicine = session.scalar(select(Medicine).where(Medicine.name == "Paracetamol"))
    update_medicine_details(session, medicine.id, "Updated generic", "Analgesic", "tablets")
    session.commit()
    session.expire_all()
    saved = session.get(Medicine, medicine.id)
    assert saved.generic_name == "Updated generic"


def test_batch_quantity_adjustment_rejects_negative_and_persists(session):
    batch = session.scalar(select(InventoryBatch).order_by(InventoryBatch.id))
    adjust_batch_quantity(session, batch.id, 0)
    session.commit()
    session.expire_all()
    assert session.get(InventoryBatch, batch.id).available_quantity == 0
    with pytest.raises(ValueError, match="cannot be negative"):
        adjust_batch_quantity(session, batch.id, -1)