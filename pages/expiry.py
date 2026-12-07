import pandas as pd
import streamlit as st

from services.analytics_service import get_expiry_analysis


def render(session) -> None:
    st.title("Expiry Intelligence")
    st.caption("Batch-level FEFO analysis estimates unused stock at expiry. Expired stock is never considered transferable.")
    results = get_expiry_analysis(session)
    rows = [{
        "Facility": item["facility"],
        "Medicine": item["medicine"],
        "Batch": item["batch_number"],
        "Quantity": item["quantity"],
        "Expiry date": item["expiry_date"],
        "Days to expiry": item["days_to_expiry"],
        "Window": item["status"],
        "Estimated used": item["estimated_consumed"],
        "Projected unused": item["at_risk_quantity"],
    } for item in results]
    frame = pd.DataFrame(rows)
    if not frame.empty:
        filter_options = ["All batches", "Expired", "Within 7 days", "Within 15 days", "Within 30 days", "Within 60 days"]
        selected = st.selectbox("Expiry window", filter_options)
        if selected != "All batches":
            frame = frame[frame["Window"] == selected]
        frame = frame.sort_values("Days to expiry")
    st.dataframe(frame, use_container_width=True, hide_index=True)

    at_risk = [item for item in results if item["is_usable"] and item["at_risk_quantity"] > 0 and item["days_to_expiry"] <= 60]
    if at_risk:
        st.subheader("Recommended review")
        for item in at_risk[:8]:
            st.warning(f"{item['facility']} · {item['medicine']} · batch {item['batch_number']}: prioritise FEFO consumption; an estimated {item['at_risk_quantity']} of {item['quantity']} units may remain at expiry.")
    expired_count = sum(not item["is_usable"] for item in results)
    if expired_count:
        st.error(f"{expired_count} expired batch record(s) are excluded from usable stock. Remove or reconcile them under authorised review; do not redistribute.")