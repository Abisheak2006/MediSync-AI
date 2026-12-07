from datetime import date, timedelta

import pandas as pd
import streamlit as st
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from database.models import Facility, FacilityMedicinePolicy, InventoryBatch, Medicine, Supplier
from services.inventory_service import (
    add_inventory_batch,
    adjust_batch_quantity,
    record_consumption,
    update_medicine_details,
)


def render(session) -> None:
    st.title("Medicine Inventory")
    st.caption("Batch-level stock records. Expired batches are visible for review but excluded from usable stock.")
    facilities = list(session.scalars(select(Facility).order_by(Facility.name)))
    medicines = list(session.scalars(select(Medicine).order_by(Medicine.name)))
    batches = list(session.scalars(select(InventoryBatch).order_by(InventoryBatch.expiry_date)))
    medicine_map = {item.id: item for item in medicines}
    facility_map = {item.id: item for item in facilities}
    rows = []
    for batch in batches:
        medicine = medicine_map[batch.medicine_id]
        rows.append({
            "Facility": facility_map[batch.facility_id].name,
            "Medicine": medicine.name,
            "Category": medicine.category,
            "Batch": batch.batch_number,
            "Quantity": batch.available_quantity,
            "Unit": medicine.unit,
            "Expiry": batch.expiry_date,
            "Status": "Expired" if batch.expiry_date < date.today() else "Usable",
        })
    frame = pd.DataFrame(rows)
    if not frame.empty:
        left, middle, right = st.columns(3)
        facility_filter = left.selectbox("Facility filter", ["All facilities", *[item.name for item in facilities]])
        category_filter = middle.selectbox("Category filter", ["All categories", *sorted(frame["Category"].unique())])
        search = right.text_input("Search medicine or batch")
        if facility_filter != "All facilities":
            frame = frame[frame["Facility"] == facility_filter]
        if category_filter != "All categories":
            frame = frame[frame["Category"] == category_filter]
        if search:
            frame = frame[frame.apply(lambda row: search.lower() in f"{row['Medicine']} {row['Batch']}".lower(), axis=1)]
    st.dataframe(frame, use_container_width=True, hide_index=True)

    if not facilities or not medicines:
        st.warning("Add a facility and medicine before creating inventory batches.")
        return

    st.subheader("Medicine catalogue")
    catalogue_add, catalogue_edit = st.tabs(["Add tracked medicine", "Edit medicine details"])
    with catalogue_add:
        with st.form("add_medicine"):
            col1, col2 = st.columns(2)
            name = col1.text_input("Medicine name")
            generic_name = col2.text_input("Generic name")
            col1, col2, col3 = st.columns(3)
            category = col1.selectbox("Category", ["Analgesic", "Antibiotic", "Antihistamine", "Diabetes care", "Rehydration", "Supplement", "Respiratory", "Cardiovascular", "Other"])
            unit = col2.text_input("Stock unit", value="units")
            tracked_facility = col3.selectbox("Track at facility", facilities, format_func=lambda item: item.name, key="new_medicine_facility")
            supplier_options = list(session.scalars(select(Supplier).order_by(Supplier.name)))
            supplier = st.selectbox("Supplier", [None, *supplier_options], format_func=lambda item: "Not specified" if item is None else item.name, key="new_medicine_supplier")
            col1, col2 = st.columns(2)
            safety = col1.number_input("Minimum safety stock", min_value=0, value=10, step=1)
            coverage = col2.number_input("Target coverage days", min_value=0, value=30, step=1)
            if st.form_submit_button("Add medicine and facility policy"):
                if not name.strip() or not generic_name.strip() or not unit.strip():
                    st.error("Medicine name, generic name, and stock unit are required.")
                else:
                    item = Medicine(name=name.strip(), generic_name=generic_name.strip(), category=category, unit=unit.strip())
                    session.add(item)
                    try:
                        session.flush()
                        session.add(FacilityMedicinePolicy(facility_id=tracked_facility.id, medicine_id=item.id, supplier_id=supplier.id if supplier else None, safety_stock=int(safety), target_coverage_days=int(coverage)))
                        session.commit()
                        st.success("Medicine and facility policy added.")
                        st.rerun()
                    except IntegrityError:
                        session.rollback()
                        st.error("That medicine name already exists.")

    with catalogue_edit:
        selected_medicine = st.selectbox("Medicine", medicines, format_func=lambda item: item.name, key="edit_medicine_id")
        edited_generic = st.text_input(
            "Generic name",
            selected_medicine.generic_name,
            key=f"edit_medicine_generic_{selected_medicine.id}",
        )
        category_choices = ["Analgesic", "Antibiotic", "Antihistamine", "Diabetes care", "Rehydration", "Supplement", "Respiratory", "Cardiovascular", "Other"]
        edited_category = st.selectbox(
            "Category",
            category_choices,
            index=category_choices.index(selected_medicine.category) if selected_medicine.category in category_choices else 8,
            key=f"edit_medicine_category_{selected_medicine.id}",
        )
        edited_unit = st.text_input(
            "Stock unit",
            selected_medicine.unit,
            key=f"edit_medicine_unit_{selected_medicine.id}",
        )
        if st.button("Save medicine details", key=f"save_medicine_{selected_medicine.id}"):
            try:
                update_medicine_details(
                    session,
                    selected_medicine.id,
                    edited_generic,
                    edited_category,
                    edited_unit,
                )
                session.commit()
                st.success("Medicine details updated.")
                st.rerun()
            except ValueError as error:
                session.rollback()
                st.error(str(error))

    st.subheader("Inventory actions")
    add_tab, update_tab, consume_tab = st.tabs(["Incoming batch", "Adjust quantity", "Record consumption"])
    with add_tab:
        with st.form("add_inventory_batch"):
            col1, col2 = st.columns(2)
            facility = col1.selectbox("Facility", facilities, format_func=lambda item: item.name, key="batch_facility")
            medicine = col2.selectbox("Medicine", medicines, format_func=lambda item: item.name, key="batch_medicine")
            col1, col2, col3 = st.columns(3)
            batch_number = col1.text_input("Batch number")
            quantity = col2.number_input("Quantity", min_value=1, value=50, step=1)
            suppliers = list(session.scalars(select(Supplier).order_by(Supplier.name)))
            supplier = col3.selectbox("Supplier", [None, *suppliers], format_func=lambda item: "Not specified" if item is None else item.name)
            col1, col2 = st.columns(2)
            manufactured = col1.date_input("Manufacturing date", value=date.today() - timedelta(days=30))
            expires = col2.date_input("Expiry date", value=date.today() + timedelta(days=180))
            if st.form_submit_button("Add batch"):
                try:
                    add_inventory_batch(session, facility.id, medicine.id, batch_number, int(quantity), manufactured, expires, supplier.id if supplier else None)
                    session.commit()
                    st.success("Inventory batch recorded.")
                    st.rerun()
                except (ValueError, IntegrityError) as error:
                    session.rollback()
                    st.error(str(error) if isinstance(error, ValueError) else "That batch number already exists at this facility.")

    with update_tab:
        if batches:
            chosen = st.selectbox(
                "Batch",
                batches,
                format_func=lambda item: f"{facility_map[item.facility_id].name} · {medicine_map[item.medicine_id].name} · {item.batch_number}",
                key="adjust_batch_id",
            )
            new_quantity = st.number_input(
                "New available quantity",
                min_value=0,
                value=int(chosen.available_quantity),
                step=1,
                key=f"adjust_quantity_{chosen.id}",
            )
            if st.button("Update quantity", key=f"save_quantity_{chosen.id}"):
                try:
                    adjust_batch_quantity(session, chosen.id, int(new_quantity))
                    session.commit()
                    st.success("Batch quantity updated.")
                    st.rerun()
                except ValueError as error:
                    session.rollback()
                    st.error(str(error))
        else:
            st.info("There are no inventory batches to adjust.")

    with consume_tab:
        with st.form("record_consumption"):
            facility = st.selectbox("Facility", facilities, format_func=lambda item: item.name, key="consume_facility")
            medicine = st.selectbox("Medicine", medicines, format_func=lambda item: item.name, key="consume_medicine")
            amount = st.number_input("Quantity consumed", min_value=1, value=1, step=1)
            consumed_on = st.date_input("Consumption date", value=date.today())
            if st.form_submit_button("Record consumption"):
                try:
                    used_batches = record_consumption(session, facility.id, medicine.id, int(amount), consumed_on)
                    session.commit()
                    st.success(f"Recorded {int(amount)} units across {len(used_batches)} FEFO-selected batch(es).")
                    st.rerun()
                except ValueError as error:
                    session.rollback()
                    st.error(str(error))