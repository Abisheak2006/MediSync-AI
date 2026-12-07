import pandas as pd
import plotly.express as px
import streamlit as st
from sqlalchemy import select

from database.models import Facility, InventoryBatch, Medicine, TransferProposal
from services.analytics_service import inventory_summary


def render(session) -> None:
    st.title("Overview Dashboard")
    st.caption("A live view of simulated medicine availability, demand risk, and redistribution options.")
    snapshot = inventory_summary(session)
    metrics = [
        ("Healthcare facilities", snapshot["facility_count"]),
        ("Medicines tracked", snapshot["medicine_count"]),
        ("Usable inventory units", f"{snapshot['total_units']:,}"),
        ("Critical stock risks", snapshot["critical_risk_count"]),
    ]
    cols = st.columns(2)
    for column, (label, value) in zip(cols, metrics):
        column.metric(label, value)
    for column, (label, value) in zip(cols, metrics[2:]):
        column.metric(label, value)
    cols = st.columns(2)
    for column, label, value in zip(
        cols,
        ["Batches expiring ≤30 days", "Safe transfer options", "Open proposals", "Expiry-risk units ≤60 days"],
        [snapshot["near_expiry_batch_count"], snapshot["redistribution_opportunities"]],
    ):
        column.metric(label, value)
    for column, label, value in zip(
        cols,
        ["Open proposals", "Expiry-risk units ≤60 days"],
        [snapshot["pending_transfer_count"], snapshot["estimated_wastage_units"]],
    ):
        column.metric(label, value)

    st.subheader("Network position")
    facilities = list(session.scalars(select(Facility).order_by(Facility.name)))
    medicines = list(session.scalars(select(Medicine).order_by(Medicine.name)))
    batches = list(session.scalars(select(InventoryBatch)))
    today = pd.Timestamp.today().date()
    totals: dict[int, int] = {facility.id: 0 for facility in facilities}
    categories: dict[str, int] = {}
    medicine_map = {medicine.id: medicine for medicine in medicines}
    for batch in batches:
        if batch.expiry_date >= today:
            totals[batch.facility_id] += batch.available_quantity
            category = medicine_map[batch.medicine_id].category
            categories[category] = categories.get(category, 0) + batch.available_quantity

    left, right = st.columns([1.2, 1])
    with left:
        st.markdown("#### Usable inventory by facility")
        facility_frame = pd.DataFrame([{"Facility": item.name, "Units": totals[item.id]} for item in facilities])
        if not facility_frame.empty:
            figure = px.bar(facility_frame, x="Facility", y="Units", color="Facility", color_discrete_sequence=["#087f82", "#2b668e", "#5a9b94", "#87b8ae", "#7892a0"])
            figure.update_layout(showlegend=False, height=300, margin=dict(l=8, r=8, t=10, b=8), paper_bgcolor="white", plot_bgcolor="white")
            st.plotly_chart(figure, use_container_width=True)
    with right:
        st.markdown("#### Inventory by medicine category")
        category_frame = pd.DataFrame([{"Category": key, "Units": value} for key, value in categories.items()])
        if not category_frame.empty:
            figure = px.pie(category_frame, names="Category", values="Units", hole=0.56, color_discrete_sequence=["#087f82", "#2b668e", "#e39a58", "#7da99c", "#a8bdc2", "#b95852"])
            figure.update_layout(height=300, margin=dict(l=8, r=8, t=10, b=8), paper_bgcolor="white", legend_title_text="")
            st.plotly_chart(figure, use_container_width=True)

    st.subheader("Demand and expiry signals")
    trend_col, expiry_col = st.columns([1.2, 1])
    with trend_col:
        st.markdown("#### Consumption trend")
        if snapshot["predictions"]:
            trend_options = {
                f"{item['facility']} · {item['medicine']}": item
                for item in snapshot["predictions"]
            }
            selected_trend = st.selectbox("Facility and medicine", list(trend_options), key="overview_demand_trend")
            trend_item = trend_options[selected_trend]
            start = pd.Timestamp.today().date() - pd.Timedelta(days=len(trend_item["history"]) - 1)
            trend_frame = pd.DataFrame({
                "Date": [start + pd.Timedelta(days=index) for index in range(len(trend_item["history"]))],
                "Units consumed": trend_item["history"],
            })
            trend_figure = px.line(trend_frame, x="Date", y="Units consumed", color_discrete_sequence=["#087f82"])
            trend_figure.add_hline(y=trend_item["average_daily_demand"], line_dash="dash", line_color="#bd6a20", annotation_text="60-day average")
            trend_figure.update_layout(height=280, margin=dict(l=8, r=8, t=10, b=8), paper_bgcolor="white", plot_bgcolor="white")
            st.plotly_chart(trend_figure, use_container_width=True)
    with expiry_col:
        st.markdown("#### Expiry window distribution")
        expiry_frame = pd.DataFrame(snapshot["expiry"])
        if not expiry_frame.empty:
            expiry_frame = expiry_frame[expiry_frame["is_usable"]]
            expiry_counts = expiry_frame.groupby("status", as_index=False)["at_risk_quantity"].sum()
            if not expiry_counts.empty:
                expiry_figure = px.bar(expiry_counts, x="status", y="at_risk_quantity", color="status", color_discrete_sequence=["#2b668e", "#e39a58", "#bd6a20", "#bb4d48", "#80a99b"])
                expiry_figure.update_layout(height=280, showlegend=False, margin=dict(l=8, r=8, t=10, b=8), paper_bgcolor="white", plot_bgcolor="white", xaxis_title="Expiry window", yaxis_title="Projected unused units")
                st.plotly_chart(expiry_figure, use_container_width=True)

    st.subheader("Priority signals")
    risk_frame = pd.DataFrame(snapshot["predictions"])
    if not risk_frame.empty:
        risk_frame = risk_frame[risk_frame["risk_level"].isin(["Critical", "High", "Medium"])]
        risk_frame = risk_frame.sort_values("days_remaining").head(8)
        if risk_frame.empty:
            st.success("No high-priority stockout signals in the current dataset.")
        else:
            facility_risk = risk_frame.groupby("facility", as_index=False).agg(AtRiskMedicines=("medicine", "count"), Critical=("risk_level", lambda values: int((values == "Critical").sum())))
            facility_risk = facility_risk.sort_values(["Critical", "AtRiskMedicines"], ascending=False)
            st.markdown("#### Facilities to review")
            st.dataframe(facility_risk, use_container_width=True, hide_index=True)
            display = risk_frame[["facility", "medicine", "usable_stock", "average_daily_demand", "days_remaining", "risk_level"]].copy()
            display.columns = ["Facility", "Medicine", "Usable units", "Avg units/day", "Days to stockout", "Risk"]
            st.dataframe(display, use_container_width=True, hide_index=True)

    alert_rows = []
    for item in snapshot["expiry"]:
        if item["is_usable"] and item["days_to_expiry"] <= 15 and item["at_risk_quantity"] > 0:
            alert_rows.append(f"Expiry: {item['facility']} · {item['medicine']} batch {item['batch_number']} has {item['at_risk_quantity']} projected unused units.")
    for item in snapshot["transfers"][:3]:
        alert_rows.append(f"Redistribution: {item.donor_facility} can offer {item.recommended_quantity} units of {item.medicine} to {item.recipient_facility}.")
    if alert_rows:
        with st.expander("Recent alerts and opportunities", expanded=False):
            for alert in alert_rows[:8]:
                st.write(f"- {alert}")
    else:
        st.info("No current expiry alerts or safe transfer opportunities.")

    persisted = list(session.scalars(select(TransferProposal).where(TransferProposal.status.in_(["Recommended", "Pending Approval", "Approved"])).order_by(TransferProposal.created_at.desc()).limit(5)))
    if persisted:
        st.markdown("#### Active transfer proposals")
        st.dataframe(
            pd.DataFrame([{
                "From": item.donor.name,
                "To": item.recipient.name,
                "Medicine": item.medicine.name,
                "Units": item.quantity,
                "Status": item.status,
            } for item in persisted]),
            use_container_width=True,
            hide_index=True,
        )