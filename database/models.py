from datetime import date, datetime, timezone

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Facility(Base):
    __tablename__ = "facilities"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    facility_type: Mapped[str] = mapped_column(String(60), nullable=False)
    location: Mapped[str] = mapped_column(String(120), nullable=False)
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    storage_capacity: Mapped[int] = mapped_column(Integer, nullable=False)
    contact_information: Mapped[str] = mapped_column(String(120), default="Demo contact")
    status: Mapped[str] = mapped_column(String(20), default="Active", nullable=False)
    transport_speed_kmh: Mapped[float] = mapped_column(Float, default=45, nullable=False)

    policies: Mapped[list["FacilityMedicinePolicy"]] = relationship(back_populates="facility", cascade="all, delete-orphan")
    batches: Mapped[list["InventoryBatch"]] = relationship(back_populates="facility", cascade="all, delete-orphan")

    __table_args__ = (CheckConstraint("storage_capacity >= 0", name="ck_facility_capacity_nonnegative"),)


class Medicine(Base):
    __tablename__ = "medicines"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    generic_name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    unit: Mapped[str] = mapped_column(String(30), default="units", nullable=False)

    policies: Mapped[list["FacilityMedicinePolicy"]] = relationship(back_populates="medicine", cascade="all, delete-orphan")
    batches: Mapped[list["InventoryBatch"]] = relationship(back_populates="medicine", cascade="all, delete-orphan")


class Supplier(Base):
    __tablename__ = "suppliers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    lead_time_days: Mapped[int] = mapped_column(Integer, nullable=False)
    contact_information: Mapped[str] = mapped_column(String(120), default="Simulated supplier")

    policies: Mapped[list["FacilityMedicinePolicy"]] = relationship(back_populates="supplier")
    batches: Mapped[list["InventoryBatch"]] = relationship(back_populates="supplier")

    __table_args__ = (CheckConstraint("lead_time_days >= 0", name="ck_supplier_lead_nonnegative"),)


class FacilityMedicinePolicy(Base):
    __tablename__ = "facility_medicine_policies"

    id: Mapped[int] = mapped_column(primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id", ondelete="CASCADE"), nullable=False)
    medicine_id: Mapped[int] = mapped_column(ForeignKey("medicines.id", ondelete="CASCADE"), nullable=False)
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"))
    safety_stock: Mapped[int] = mapped_column(Integer, default=10, nullable=False)
    target_coverage_days: Mapped[int] = mapped_column(Integer, default=30, nullable=False)

    facility: Mapped[Facility] = relationship(back_populates="policies")
    medicine: Mapped[Medicine] = relationship(back_populates="policies")
    supplier: Mapped[Supplier | None] = relationship(back_populates="policies")

    __table_args__ = (
        UniqueConstraint("facility_id", "medicine_id", name="uq_facility_medicine_policy"),
        CheckConstraint("safety_stock >= 0", name="ck_policy_safety_nonnegative"),
        CheckConstraint("target_coverage_days >= 0", name="ck_policy_coverage_nonnegative"),
    )


class InventoryBatch(Base):
    __tablename__ = "inventory_batches"

    id: Mapped[int] = mapped_column(primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id", ondelete="CASCADE"), nullable=False)
    medicine_id: Mapped[int] = mapped_column(ForeignKey("medicines.id", ondelete="CASCADE"), nullable=False)
    supplier_id: Mapped[int | None] = mapped_column(ForeignKey("suppliers.id"))
    batch_number: Mapped[str] = mapped_column(String(60), nullable=False)
    available_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    manufacturing_date: Mapped[date] = mapped_column(Date, nullable=False)
    expiry_date: Mapped[date] = mapped_column(Date, nullable=False)
    last_updated: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    facility: Mapped[Facility] = relationship(back_populates="batches")
    medicine: Mapped[Medicine] = relationship(back_populates="batches")
    supplier: Mapped[Supplier | None] = relationship(back_populates="batches")

    __table_args__ = (
        UniqueConstraint("facility_id", "medicine_id", "batch_number", name="uq_inventory_batch"),
        CheckConstraint("available_quantity >= 0", name="ck_batch_quantity_nonnegative"),
        CheckConstraint("expiry_date > manufacturing_date", name="ck_batch_expiry_after_manufacture"),
    )


class ConsumptionHistory(Base):
    __tablename__ = "consumption_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id", ondelete="CASCADE"), nullable=False)
    medicine_id: Mapped[int] = mapped_column(ForeignKey("medicines.id", ondelete="CASCADE"), nullable=False)
    consumption_date: Mapped[date] = mapped_column(Date, nullable=False)
    quantity: Mapped[float] = mapped_column(Float, nullable=False)

    __table_args__ = (
        UniqueConstraint("facility_id", "medicine_id", "consumption_date", name="uq_daily_consumption"),
        CheckConstraint("quantity >= 0", name="ck_consumption_nonnegative"),
    )


class TransferProposal(Base):
    __tablename__ = "transfer_proposals"

    id: Mapped[int] = mapped_column(primary_key=True)
    donor_facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"), nullable=False)
    recipient_facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"), nullable=False)
    medicine_id: Mapped[int] = mapped_column(ForeignKey("medicines.id"), nullable=False)
    batch_id: Mapped[int | None] = mapped_column(ForeignKey("inventory_batches.id"))
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    transit_days: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="Recommended", nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    donor: Mapped[Facility] = relationship(foreign_keys=[donor_facility_id])
    recipient: Mapped[Facility] = relationship(foreign_keys=[recipient_facility_id])
    medicine: Mapped[Medicine] = relationship()
    batch: Mapped[InventoryBatch | None] = relationship()

    __table_args__ = (
        CheckConstraint("quantity > 0", name="ck_transfer_quantity_positive"),
        CheckConstraint("donor_facility_id != recipient_facility_id", name="ck_transfer_distinct_facilities"),
    )


class ProcurementRecord(Base):
    __tablename__ = "procurement_records"

    id: Mapped[int] = mapped_column(primary_key=True)
    facility_id: Mapped[int] = mapped_column(ForeignKey("facilities.id"), nullable=False)
    medicine_id: Mapped[int] = mapped_column(ForeignKey("medicines.id"), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(24), default="Proposed", nullable=False)
    expected_delivery_date: Mapped[date | None] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)

    facility: Mapped[Facility] = relationship()
    medicine: Mapped[Medicine] = relationship()

    __table_args__ = (CheckConstraint("quantity > 0", name="ck_procurement_quantity_positive"),)


class Alert(Base):
    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(primary_key=True)
    facility_id: Mapped[int | None] = mapped_column(ForeignKey("facilities.id", ondelete="SET NULL"))
    medicine_id: Mapped[int | None] = mapped_column(ForeignKey("medicines.id", ondelete="SET NULL"))
    severity: Mapped[str] = mapped_column(String(20), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)
    acknowledged: Mapped[bool] = mapped_column(default=False, nullable=False)


class DecisionEvent(Base):
    __tablename__ = "decision_history"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_type: Mapped[str] = mapped_column(String(40), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    reference_id: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now, nullable=False)