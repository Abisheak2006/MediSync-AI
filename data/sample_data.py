from datetime import date, timedelta

import numpy as np
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from database.connection import get_session, initialize_database
from database.models import (
    ConsumptionHistory,
    Facility,
    FacilityMedicinePolicy,
    InventoryBatch,
    Medicine,
    Supplier,
)


FACILITIES = [
    ("Facility A", "Coimbatore", 11.0168, 76.9558, 18000),
    ("Facility B", "Tiruppur", 11.1085, 77.3411, 18000),
    ("Facility C", "Erode", 11.3410, 77.7172, 14000),
    ("Facility D", "Salem", 11.6643, 78.1460, 16000),
    ("Facility E", "Chidambaram", 11.3990, 79.6910, 12000),
]

MEDICINES = [
    ("Paracetamol", "Paracetamol", "Analgesic", "tablets", 4.0),
    ("Amoxicillin", "Amoxicillin", "Antibiotic", "capsules", 2.4),
    ("Cetirizine", "Cetirizine", "Antihistamine", "tablets", 1.8),
    ("Metformin", "Metformin", "Diabetes care", "tablets", 3.2),
    ("ORS", "Oral rehydration salts", "Rehydration", "sachets", 2.1),
    ("Ibuprofen", "Ibuprofen", "Analgesic", "tablets", 1.7),
    ("Azithromycin", "Azithromycin", "Antibiotic", "tablets", 1.3),
    ("Iron and Folic Acid", "Ferrous sulfate and folic acid", "Supplement", "tablets", 2.8),
    ("Salbutamol", "Salbutamol", "Respiratory", "inhalers", 0.8),
    ("Omeprazole", "Omeprazole", "Gastrointestinal", "capsules", 1.5),
    ("Zinc Sulfate", "Zinc sulfate", "Supplement", "tablets", 1.2),
    ("Amlodipine", "Amlodipine", "Cardiovascular", "tablets", 2.2),
]

SUPPLIER_NAMES = ["Southern MedSupply (simulated)", "Regional Health Logistics (simulated)", "Community Pharma Network (simulated)"]


def seed_demo_data(session: Session | None = None) -> bool:
    """Insert the deterministic demo dataset once; return whether rows were added."""
    owns_session = session is None
    if owns_session:
        initialize_database()
    active_session = session or get_session()
    try:
        existing_count = active_session.scalar(select(func.count()).select_from(Facility)) or 0
        if existing_count:
            return False

        today = date.today()
        suppliers = [
            Supplier(name=name, lead_time_days=4 + index * 3)
            for index, name in enumerate(SUPPLIER_NAMES)
        ]
        facilities = [
            Facility(
                name=name,
                facility_type="Community health centre" if index % 2 == 0 else "Primary care clinic",
                location=location,
                latitude=latitude,
                longitude=longitude,
                storage_capacity=capacity,
                contact_information=f"simulated-contact-{index + 1}@example.invalid",
                transport_speed_kmh=42 + index * 3,
            )
            for index, (name, location, latitude, longitude, capacity) in enumerate(FACILITIES)
        ]
        medicines = [
            Medicine(name=name, generic_name=generic, category=category, unit=unit)
            for name, generic, category, unit, _ in MEDICINES
        ]
        active_session.add_all([*suppliers, *facilities, *medicines])
        active_session.flush()

        rng = np.random.default_rng(20261206)
        facility_demand_factors = [1.18, 0.92, 0.78, 1.06, 0.84]
        history_start = today - timedelta(days=89)

        for facility_index, facility in enumerate(facilities):
            for medicine_index, medicine in enumerate(medicines):
                base_demand = MEDICINES[medicine_index][4] * facility_demand_factors[facility_index]
                daily_values: list[float] = []
                for day_offset in range(90):
                    pattern = 1.0
                    if medicine.name == "Paracetamol" and facility.name == "Facility A":
                        pattern += day_offset * 0.0015
                    elif medicine.name == "Cetirizine":
                        pattern += 0.18 * np.sin(day_offset / 13 + facility_index)
                    elif medicine.name == "ORS":
                        pattern += 0.22 * np.sin(day_offset / 8 + facility_index * 0.5)
                    demand = float(rng.poisson(max(0.05, base_demand * pattern)))
                    daily_values.append(demand)
                    active_session.add(
                        ConsumptionHistory(
                            facility_id=facility.id,
                            medicine_id=medicine.id,
                            consumption_date=history_start + timedelta(days=day_offset),
                            quantity=demand,
                        )
                    )

                average_demand = sum(daily_values) / len(daily_values)
                supplier = suppliers[(facility_index + medicine_index) % len(suppliers)]
                safety_stock = max(8, round(average_demand * (4 + medicine_index % 4)))
                lead_time = supplier.lead_time_days
                active_session.add(
                    FacilityMedicinePolicy(
                        facility_id=facility.id,
                        medicine_id=medicine.id,
                        supplier_id=supplier.id,
                        safety_stock=safety_stock,
                        target_coverage_days=30,
                    )
                )

                coverage_days = 22 + ((facility_index * 7 + medicine_index * 5) % 25)
                quantity = max(safety_stock // 2, round(average_demand * coverage_days))
                if facility.name == "Facility A" and medicine.name == "Paracetamol":
                    quantity = 12
                elif facility.name == "Facility B" and medicine.name == "Paracetamol":
                    quantity = 420
                elif facility.name == "Facility D" and medicine.name == "Metformin":
                    quantity = 18
                elif medicine.name == "Metformin":
                    quantity = max(safety_stock + 1, round(average_demand * (lead_time + 5)))

                first_quantity = max(1, round(quantity * 0.7))
                second_quantity = max(0, quantity - first_quantity)
                first_expiry = today + timedelta(days=190 + (facility_index + medicine_index) % 100)
                second_expiry = today + timedelta(days=310 + (facility_index * 3 + medicine_index) % 100)
                if facility.name == "Facility C" and medicine.name == "Amoxicillin":
                    first_quantity = min(quantity, max(45, round(average_demand * 22)))
                    second_quantity = quantity - first_quantity
                    first_expiry = today + timedelta(days=9)

                active_session.add(
                    InventoryBatch(
                        facility_id=facility.id,
                        medicine_id=medicine.id,
                        supplier_id=supplier.id,
                        batch_number=f"SIM-{facility_index + 1:02d}-{medicine_index + 1:02d}-A",
                        available_quantity=first_quantity,
                        manufacturing_date=today - timedelta(days=180),
                        expiry_date=first_expiry,
                    )
                )
                if second_quantity:
                    active_session.add(
                        InventoryBatch(
                            facility_id=facility.id,
                            medicine_id=medicine.id,
                            supplier_id=supplier.id,
                            batch_number=f"SIM-{facility_index + 1:02d}-{medicine_index + 1:02d}-B",
                            available_quantity=second_quantity,
                            manufacturing_date=today - timedelta(days=120),
                            expiry_date=second_expiry,
                        )
                    )

        active_session.commit()
        return True
    except Exception:
        active_session.rollback()
        raise
    finally:
        if owns_session:
            active_session.close()


def reset_demo_data() -> None:
    """Explicitly reset all application tables and repopulate simulated records."""
    from database.connection import engine
    from database.models import Base

    Base.metadata.drop_all(engine)
    initialize_database()
    seed_demo_data()