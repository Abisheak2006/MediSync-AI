import pandas as pd
import streamlit as st
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from database.models import Facility, FacilityMedicinePolicy, InventoryBatch
from services.analytics_service import get_stockout_predictions, get_transfer_recommendations
from services.inventory_service import delete_facility


def render(session) -> None:
    st.title("Healthcare Facilities")
    st.caption("Manage fictional facilities used in this demonstration network.")
    facilities = list(session.scalars(select(Facility).order_by(Facility.name)))
    predictions = get_stockout_predictions(session)
    transfers = get_transfer_recommendations(session)
    rows = []
    for facility in facilities:
        stock = sum(batch.available_quantity for batch in session.scalars(select(InventoryBatch).where(InventoryBatch.facility_id == facility.id, InventoryBatch.expiry_date >= pd.Timestamp.today().date())))
        risk_count = sum(item["facility_id"] == facility.id and item["risk_level"] in {"Critical", "High"} for item in predictions)
        donor_count = sum(item.donor_facility_id == facility.id for item in transfers)
        rows.append({"Facility": facility.name, "Type": facility.facility_type, "Location": facility.location, "Usable units": stock, "High/critical risks": risk_count, "Donation options": donor_count, "Status": facility.status})
    frame = pd.DataFrame(rows)
    search_col, location_col = st.columns([1.2, 1])
    search = search_col.text_input("Search facilities")
    locations = ["All locations", *sorted({item.location for item in facilities})]
    location = location_col.selectbox("Location", locations)
    if search:
        frame = frame[frame["Facility"].str.contains(search, case=False) | frame["Location"].str.contains(search, case=False)]
    if location != "All locations":
        frame = frame[frame["Location"] == location]
    st.dataframe(frame, use_container_width=True, hide_index=True)

    st.subheader("Facility details")
    selected_name = st.selectbox("Select a facility to review or edit", [item.name for item in facilities])
    selected = next(item for item in facilities if item.name == selected_name)
    with st.form("edit_facility"):
        name = st.text_input("Facility name", selected.name)
        location = st.text_input("Location", selected.location)
        facility_type = st.selectbox("Facility type", ["Community health centre", "Primary care clinic", "District hospital", "Other"], index=["Community health centre", "Primary care clinic", "District hospital", "Other"].index(selected.facility_type) if selected.facility_type in ["Community health centre", "Primary care clinic", "District hospital", "Other"] else 3)
        latitude = st.number_input("Latitude", value=float(selected.latitude), format="%.5f")
        longitude = st.number_input("Longitude", value=float(selected.longitude), format="%.5f")
        capacity = st.number_input("Storage capacity (units)", min_value=1, value=int(selected.storage_capacity), step=100)
        speed = st.number_input("Average transport speed (km/h)", min_value=1.0, value=float(selected.transport_speed_kmh), step=1.0)
        contact = st.text_input("Contact information", selected.contact_information)
        statuses = ["Active", "Inactive", "Maintenance"]
        status = st.selectbox("Status", statuses, index=statuses.index(selected.status) if selected.status in statuses else 0)
        if st.form_submit_button("Save facility details"):
            if not name.strip() or not -90 <= latitude <= 90 or not -180 <= longitude <= 180:
                st.error("Enter a name and valid geographic coordinates.")
            else:
                selected.name = name.strip()
                selected.location = location.strip()
                selected.facility_type = facility_type
                selected.latitude = latitude
                selected.longitude = longitude
                selected.storage_capacity = int(capacity)
                selected.transport_speed_kmh = speed
                selected.contact_information = contact.strip()
                selected.status = status
                try:
                    session.commit()
                    st.success("Facility details updated.")
                    st.rerun()
                except IntegrityError:
                    session.rollback()
                    st.error("That facility name is already in use.")

    with st.expander("Add a fictional facility"):
        with st.form("add_facility"):
            new_name = st.text_input("Name", key="new_facility_name")
            new_location = st.text_input("Location", key="new_facility_location")
            new_type = st.selectbox("Type", ["Community health centre", "Primary care clinic", "District hospital", "Other"], key="new_facility_type")
            left, right = st.columns(2)
            new_lat = left.number_input("Latitude", value=11.0, format="%.5f", key="new_facility_lat")
            new_lon = right.number_input("Longitude", value=77.0, format="%.5f", key="new_facility_lon")
            new_capacity = st.number_input("Storage capacity", min_value=1, value=10000, step=100, key="new_facility_capacity")
            submitted = st.form_submit_button("Add facility")
            if submitted:
                if not new_name.strip() or not new_location.strip() or not -90 <= new_lat <= 90 or not -180 <= new_lon <= 180:
                    st.error("Provide a name, location, and valid coordinates.")
                else:
                    session.add(Facility(name=new_name.strip(), location=new_location.strip(), facility_type=new_type, latitude=new_lat, longitude=new_lon, storage_capacity=int(new_capacity)))
                    try:
                        session.commit()
                        st.success("Fictional facility added.")
                        st.rerun()
                    except IntegrityError:
                        session.rollback()
                        st.error("A facility with that name already exists.")

    st.markdown("#### Facility inventory")
    selected_id = selected.id
    policies = list(session.scalars(select(FacilityMedicinePolicy).where(FacilityMedicinePolicy.facility_id == selected_id)))
    if policies:
        st.caption(f"{len(policies)} medicine policies are currently configured for {selected.name}.")
    else:
        st.info("No medicine policies are configured for this facility yet.")
    inventory = list(session.scalars(select(InventoryBatch).where(InventoryBatch.facility_id == selected_id).order_by(InventoryBatch.expiry_date)))
    st.dataframe(pd.DataFrame([{
        "Medicine": batch.medicine.name,
        "Batch": batch.batch_number,
        "Quantity": batch.available_quantity,
        "Expiry": batch.expiry_date,
        "Status": "Expired" if batch.expiry_date < pd.Timestamp.today().date() else "Usable",
    } for batch in inventory]), use_container_width=True, hide_index=True)

    st.subheader("Remove facility")
    st.caption("Facilities with recorded procurement or transfer history are retained for auditability.")
    confirm_delete = st.checkbox(f"Confirm removal of {selected.name}", key=f"delete-facility-{selected.id}")
    if st.button("Delete selected facility", disabled=not confirm_delete):
        try:
            delete_facility(session, selected.id)
            session.commit()
            st.success("Facility removed.")
            st.rerun()
        except ValueError as error:
            session.rollback()
            st.error(str(error))