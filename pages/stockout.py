from datetime import date, timedelta
from math import isinf

import pandas as pd
import plotly.express as px
import streamlit as st

from services.analytics_service import get_stockout_predictions


def render(session) -> None:
    st.title("Stockout Prediction")
    st.caption("A 60-day moving-average baseline. Estimates are operational signals, not clinically validated predictions.")
    predictions = get_stockout_predictions(session)
    rows = []
    for item in predictions:
        rows.append({
            "Facility": item["facility"],
            "Medicine": item["medicine"],
            "Usable stock": item["usable_stock"],
            "Average units/day": round(item["average_daily_demand"], 2),
            "Predicted stockout date": item["stockout_date"].isoformat() if item["stockout_date"] else "No demand recorded",
            "Days remaining": "No forecast" if isinf(item["days_remaining"]) else round(item["days_remaining"], 1),
            "Risk": item["risk_level"],
            "Reorder point": round(item["reorder_point"], 1),
            "Forecast basis": item["forecast_basis"],
        })
    frame = pd.DataFrame(rows)
    if not frame.empty:
        risk = st.multiselect("Risk levels", ["Critical", "High", "Medium", "Low"], default=["Critical", "High", "Medium", "Low"])
        frame = frame[frame["Risk"].isin(risk)]
    st.dataframe(frame, use_container_width=True, hide_index=True)

    st.subheader("Consumption history")
    if predictions:
        facilities = sorted({row["facility"] for row in predictions})
        selected_facility = st.selectbox("Facility", facilities)
        medicines = sorted({row["medicine"] for row in predictions if row["facility"] == selected_facility})
        selected_medicine = st.selectbox("Medicine", medicines)
        series = next(row for row in predictions if row["facility"] == selected_facility and row["medicine"] == selected_medicine)
        start = date.today() - timedelta(days=len(series["history"]) - 1)
        chart = pd.DataFrame({"Date": [start + timedelta(days=index) for index in range(len(series["history"]))], "Units consumed": series["history"]})
        figure = px.line(chart, x="Date", y="Units consumed", color_discrete_sequence=["#087f82"])
        figure.add_hline(y=series["average_daily_demand"], line_dash="dash", line_color="#bd6a20", annotation_text="60-day average")
        figure.update_layout(height=330, margin=dict(l=8, r=8, t=15, b=8), paper_bgcolor="white", plot_bgcolor="white")
        st.plotly_chart(figure, use_container_width=True)
        with st.expander("How to read the estimate"):
            st.write("Average daily demand is total recorded consumption divided by the full 60-day window, including zero-use days. Days to stockout divides usable, unexpired units by average demand. The reorder point protects expected demand during supplier lead time plus the configured safety stock.")