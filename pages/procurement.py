from datetime import date, timedelta

import pandas as pd
import streamlit as st
from sqlalchemy import select

from database.models import Facility, Medicine, ProcurementRecord
from services.analytics_service import get_procurement_recommendations, get_transfer_recommendations
from services.workflow_service import create_procurement_proposal, update_procurement_status


def render(session) -> None:
    st.title("Procurement Planning")
    st.caption("Calculated from usable stock, expected lead-time demand, safety stock, and approved incoming/outgoing commitments.")
    recommendations = get_procurement_recommendations(session)
    transfer_options = get_transfer_recommendations(session)
    transfer_cover = {}
    for item in transfer_options:
        key = (item.recipient_facility_id, item.medicine_id)
        transfer_cover[key] = transfer_cover.get(key, 0) + item.recommended_quantity
    rows = []
    for item in recommendations:
        rows.append({
            "Facility": item["facility"],
            "Medicine": item["medicine"],
            "Usable stock": item["current_usable_stock"],
            "Average/day": round(item["average_daily_demand"], 2),
            "Lead days": item["supplier_lead_time_days"],
            "Reorder point": round(item["reorder_point"], 1),
            "Suggested purchase": item["suggested_purchase_quantity"],
            "Safe transfer candidate units": transfer_cover.get((item["facility_id"], item["medicine_id"]), 0),
            "Urgency": item["urgency"],
            "Explanation": item["explanation"],
        })
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    st.info("Potential redistribution is shown separately and is not counted as available stock until a transfer is approved. Review feasible transfers before creating a purchase proposal.")

    positive = [item for item in recommendations if item["suggested_purchase_quantity"] > 0]
    if positive:
        st.subheader("Create procurement proposal")
        labels = {f"{item['facility']} · {item['medicine']} · {item['suggested_purchase_quantity']} units": item for item in positive}
        with st.form("create_procurement"):
            selection = st.selectbox("Calculated requirement", list(labels))
            expected_date = st.date_input("Expected delivery date", value=date.today() + timedelta(days=14))
            if st.form_submit_button("Create proposal"):
                item = labels[selection]
                create_procurement_proposal(session, item["facility_id"], item["medicine_id"], item["suggested_purchase_quantity"], expected_date)
                session.commit()
                st.success("Procurement proposal created for human review.")
                st.rerun()

    records = list(session.scalars(select(ProcurementRecord).order_by(ProcurementRecord.created_at.desc())))
    if records:
        st.subheader("Procurement workflow")
        for record in records:
            left, middle, right = st.columns([3, 1, 2])
            left.write(f"{record.facility.name} · {record.medicine.name} · {record.quantity} {record.medicine.unit}")
            middle.write(record.status)
            right.write(f"Expected: {record.expected_delivery_date or 'Not set'}")
            if record.status == "Proposed":
                if right.button("Approve", key=f"proc-approve-{record.id}"):
                    update_procurement_status(session, record.id, "Approved")
                    session.commit()
                    st.rerun()
                if right.button("Reject", key=f"proc-reject-{record.id}"):
                    update_procurement_status(session, record.id, "Rejected")
                    session.commit()
                    st.rerun()
            elif record.status == "Approved":
                if right.button("Mark ordered", key=f"proc-order-{record.id}"):
                    update_procurement_status(session, record.id, "Ordered")
                    session.commit()
                    st.rerun()