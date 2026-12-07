from datetime import date, timedelta

import pytest

from core.redistribution import (
    FacilityStock,
    TransferBatch,
    donor_surplus,
    haversine_distance_km,
    recipient_shortage,
    recommend_transfers,
)


TODAY = date(2026, 1, 1)


def facility(
    facility_id,
    name,
    stock,
    demand,
    lead,
    safety,
    batches=(),
    latitude=11.0,
    longitude=77.0,
    capacity=1000,
    incoming=0,
    outgoing=0,
):
    return FacilityStock(
        facility_id=facility_id,
        facility_name=name,
        latitude=latitude,
        longitude=longitude,
        transport_speed_kmh=50,
        storage_capacity_remaining=capacity,
        medicine_id=1,
        medicine_name="Demo medicine",
        usable_stock=stock,
        average_daily_demand=demand,
        supplier_lead_time_days=lead,
        safety_stock=safety,
        batches=tuple(batches),
        approved_incoming=incoming,
        approved_outgoing=outgoing,
    )


def test_donor_surplus_and_recipient_requirement_respect_commitments():
    assert donor_surplus(100, 3, 5, 10, approved_outgoing=4) == 71
    assert recipient_shortage(20, 3, 4, 8, approved_incoming=3) == 0
    assert recipient_shortage(0, 0, 4, 8) == 8


def test_recommendation_is_capped_by_shortage_surplus_and_transport():
    donor = facility(
        1, "Donor", 200, 2, 5, 10,
        [TransferBatch(11, "BATCH-11", 40, TODAY + timedelta(days=60))],
    )
    recipient = facility(2, "Recipient", 0, 2, 5, 10, latitude=11.1)
    [proposal] = recommend_transfers([donor, recipient], TODAY)
    assert proposal.recommended_quantity == 20
    assert proposal.recommended_quantity <= proposal.available_surplus
    assert proposal.batch_number == "BATCH-11"
    assert proposal.distance_km > 0
    assert proposal.transit_days > 0


def test_transport_capacity_and_recipient_storage_are_respected():
    donor = facility(1, "Donor", 200, 1, 2, 5, [TransferBatch(1, "A", 50, TODAY + timedelta(days=90))])
    recipient = facility(2, "Recipient", 0, 2, 10, 5, latitude=11.05, capacity=4)
    [proposal] = recommend_transfers([donor, recipient], TODAY, transport_capacity=3)
    assert proposal.recommended_quantity == 3


def test_expired_batch_is_excluded_on_an_otherwise_feasible_route():
    donor = facility(
        1, "Donor", 200, 1, 2, 5,
        [TransferBatch(1, "EXPIRED", 50, TODAY - timedelta(days=1))],
    )
    recipient = facility(2, "Recipient", 0, 2, 10, 5, latitude=11.01)
    assert haversine_distance_km(donor.latitude, donor.longitude, recipient.latitude, recipient.longitude) < 300
    assert recommend_transfers([donor, recipient], TODAY) == []


def test_unreachable_facilities_are_excluded():
    donor = facility(
        1, "Donor", 200, 1, 2, 5,
        [TransferBatch(1, "VALID", 50, TODAY + timedelta(days=90))],
    )
    recipient = facility(2, "Recipient", 0, 2, 10, 5, latitude=15.0)
    assert recommend_transfers([donor, recipient], TODAY, max_distance_km=100) == []


def test_batch_with_insufficient_shelf_life_for_transit_and_use_is_excluded():
    donor = facility(
        1,
        "Donor",
        200,
        1,
        2,
        5,
        [TransferBatch(1, "TOO-SOON", 30, TODAY + timedelta(days=1))],
    )
    recipient = facility(2, "Recipient", 0, 0.1, 5, 5, latitude=11.01)
    assert recommend_transfers([donor, recipient], TODAY) == []


def test_no_donor_or_no_shortage_means_no_proposal():
    no_surplus = facility(1, "Low stock", 15, 2, 5, 10, [TransferBatch(1, "A", 10, TODAY + timedelta(days=20))])
    no_shortage = facility(2, "Covered", 10, 1, 5, 5, [TransferBatch(2, "B", 10, TODAY + timedelta(days=100))])
    assert recommend_transfers([no_surplus, no_shortage], TODAY) == []


def test_approved_incoming_and_outgoing_commitments_change_quantities():
    donor = facility(
        1, "Donor", 200, 2, 5, 10,
        [TransferBatch(1, "A", 100, TODAY + timedelta(days=100))], outgoing=60,
    )
    recipient = facility(2, "Recipient", 0, 2, 5, 10, incoming=12)
    [proposal] = recommend_transfers([donor, recipient], TODAY)
    assert proposal.available_surplus == 120
    assert proposal.recipient_shortage == 8
    assert proposal.recommended_quantity == 8


def test_batch_quantity_cannot_be_allocated_twice():
    donor = facility(1, "Donor", 200, 1, 5, 10, [TransferBatch(1, "LIMITED", 8, TODAY + timedelta(days=100))])
    recipient_a = facility(2, "Recipient A", 0, 1, 5, 5, latitude=11.01)
    recipient_b = facility(3, "Recipient B", 0, 1, 5, 5, latitude=11.02)
    proposals = recommend_transfers([donor, recipient_a, recipient_b], TODAY)
    assert sum(proposal.recommended_quantity for proposal in proposals) == 8


def test_distance_and_negative_values():
    assert haversine_distance_km(11, 77, 11, 77) == 0
    with pytest.raises(ValueError):
        donor_surplus(-1, 1, 1, 1)
    with pytest.raises(ValueError):
        recommend_transfers([], TODAY, transport_capacity=-1)