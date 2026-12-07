from dataclasses import dataclass
from datetime import date
from math import ceil, floor, radians, sin, cos, sqrt, atan2
from typing import Iterable


@dataclass(frozen=True)
class TransferBatch:
    batch_id: int | str
    batch_number: str
    quantity: int
    expiry_date: date


@dataclass(frozen=True)
class FacilityStock:
    facility_id: int | str
    facility_name: str
    latitude: float
    longitude: float
    transport_speed_kmh: float
    storage_capacity_remaining: int
    medicine_id: int | str
    medicine_name: str
    usable_stock: int
    average_daily_demand: float
    supplier_lead_time_days: int
    safety_stock: int
    batches: tuple[TransferBatch, ...]
    approved_incoming: int = 0
    approved_outgoing: int = 0


@dataclass(frozen=True)
class TransferRecommendation:
    donor_facility_id: int | str
    donor_facility: str
    recipient_facility_id: int | str
    recipient_facility: str
    medicine_id: int | str
    medicine: str
    batch_id: int | str
    batch_number: str
    available_surplus: int
    recipient_shortage: int
    recommended_quantity: int
    expiry_date: date
    distance_km: float
    transit_days: float
    reason: str
    expected_benefit: str


def haversine_distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    earth_radius_km = 6371.0
    delta_lat = radians(lat2 - lat1)
    delta_lon = radians(lon2 - lon1)
    arc = sin(delta_lat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(delta_lon / 2) ** 2
    return 2 * earth_radius_km * atan2(sqrt(arc), sqrt(1 - arc))


def donor_surplus(
    usable_stock: int,
    average_daily_demand: float,
    supplier_lead_time_days: int,
    safety_stock: int,
    approved_outgoing: int = 0,
) -> int:
    if min(usable_stock, supplier_lead_time_days, safety_stock, approved_outgoing) < 0 or average_daily_demand < 0:
        raise ValueError("Stock, demand, lead time, safety stock, and commitments cannot be negative.")
    protected_stock = ceil(average_daily_demand * supplier_lead_time_days) + safety_stock + approved_outgoing
    return max(0, usable_stock - protected_stock)


def recipient_shortage(
    usable_stock: int,
    average_daily_demand: float,
    supplier_lead_time_days: int,
    safety_stock: int,
    approved_incoming: int = 0,
) -> int:
    if min(usable_stock, supplier_lead_time_days, safety_stock, approved_incoming) < 0 or average_daily_demand < 0:
        raise ValueError("Stock, demand, lead time, safety stock, and commitments cannot be negative.")
    requirement = ceil(average_daily_demand * supplier_lead_time_days) + safety_stock
    return max(0, requirement - usable_stock - approved_incoming)


def recommend_transfers(
    facilities: Iterable[FacilityStock],
    as_of: date | None = None,
    max_distance_km: float = 300.0,
    transport_capacity: int | None = None,
) -> list[TransferRecommendation]:
    today = as_of or date.today()
    records = list(facilities)
    if max_distance_km < 0 or (transport_capacity is not None and transport_capacity < 0):
        raise ValueError("Distance and transport capacity cannot be negative.")
    recommendations: list[TransferRecommendation] = []

    medicine_ids = {record.medicine_id for record in records}
    for medicine_id in medicine_ids:
        medicine_records = [record for record in records if record.medicine_id == medicine_id]
        donors = sorted(
            [
                (
                record,
                donor_surplus(
                    record.usable_stock,
                    record.average_daily_demand,
                    record.supplier_lead_time_days,
                    record.safety_stock,
                    record.approved_outgoing,
                ),
                )
                for record in medicine_records
                if record.usable_stock > 0
            ],
            key=lambda item: (-item[1], str(item[0].facility_id)),
        )
        recipients = sorted(
            [
                (
                    record,
                    recipient_shortage(
                        record.usable_stock,
                        record.average_daily_demand,
                        record.supplier_lead_time_days,
                        record.safety_stock,
                        record.approved_incoming,
                    ),
                )
                for record in medicine_records
            ],
            key=lambda item: (-item[1], str(item[0].facility_id)),
        )

        donor_remaining = {record.facility_id: surplus for record, surplus in donors}
        batch_remaining = {
            (record.facility_id, batch.batch_id): batch.quantity
            for record, _ in donors
            for batch in record.batches
        }
        recipient_remaining = {record.facility_id: shortage for record, shortage in recipients}
        for recipient, shortage in recipients:
            if shortage <= 0:
                continue
            for donor, _ in donors:
                available_surplus = donor_remaining[donor.facility_id]
                if available_surplus <= 0 or donor.facility_id == recipient.facility_id:
                    continue
                if recipient_remaining[recipient.facility_id] <= 0:
                    break
                if donor.transport_speed_kmh <= 0 or recipient.storage_capacity_remaining <= 0:
                    continue

                distance = haversine_distance_km(donor.latitude, donor.longitude, recipient.latitude, recipient.longitude)
                if distance > max_distance_km:
                    continue
                transit_days = distance / donor.transport_speed_kmh / 8.0
                demand = recipient.average_daily_demand
                need = recipient_remaining[recipient.facility_id]
                storage_limit = recipient.storage_capacity_remaining
                batch_candidates = sorted(donor.batches, key=lambda batch: (batch.expiry_date, str(batch.batch_id)))
                for batch in batch_candidates:
                    days_to_expiry = (batch.expiry_date - today).days
                    if days_to_expiry <= transit_days or batch.quantity <= 0:
                        continue
                    remaining_surplus = donor_remaining[donor.facility_id]
                    expiry_usable = floor(demand * max(0.0, days_to_expiry - transit_days)) if demand > 0 else batch.quantity
                    quantity = min(
                        remaining_surplus,
                        need,
                        batch_remaining[(donor.facility_id, batch.batch_id)],
                        expiry_usable,
                        storage_limit,
                        transport_capacity if transport_capacity is not None else batch.quantity,
                    )
                    if quantity <= 0:
                        continue
                    if demand > 0 and quantity / demand + transit_days > days_to_expiry:
                        continue

                    recommendations.append(
                        TransferRecommendation(
                            donor_facility_id=donor.facility_id,
                            donor_facility=donor.facility_name,
                            recipient_facility_id=recipient.facility_id,
                            recipient_facility=recipient.facility_name,
                            medicine_id=medicine_id,
                            medicine=recipient.medicine_name,
                            batch_id=batch.batch_id,
                            batch_number=batch.batch_number,
                            available_surplus=available_surplus,
                            recipient_shortage=shortage,
                            recommended_quantity=quantity,
                            expiry_date=batch.expiry_date,
                            distance_km=distance,
                            transit_days=transit_days,
                            reason=(
                                f"{recipient.facility_name} is short by {shortage} units before supplier replenishment; "
                                f"{donor.facility_name} retains its lead-time demand and safety stock after this transfer."
                            ),
                            expected_benefit=f"Adds up to {quantity / demand:.1f} days of recipient demand before the batch expiry."
                            if demand > 0
                            else "Covers part of the recipient's calculated replenishment requirement.",
                        )
                    )
                    donor_remaining[donor.facility_id] -= quantity
                    batch_remaining[(donor.facility_id, batch.batch_id)] -= quantity
                    recipient_remaining[recipient.facility_id] -= quantity
                    storage_limit -= quantity
                    if recipient_remaining[recipient.facility_id] <= 0 or storage_limit <= 0:
                        break

    return sorted(
        recommendations,
        key=lambda item: (
            item.transit_days,
            -item.recommended_quantity,
            item.expiry_date,
            item.donor_facility,
        ),
    )