import streamlit as st

from services.report_service import REPORT_NAMES, csv_bytes, report_dataframe


def render(session) -> None:
    st.title("Reports and Analytics")
    st.caption("Exports are generated from the current database and include the report generation date.")
    report_name = st.selectbox("Report type", REPORT_NAMES)
    frame = report_dataframe(session, report_name)
    st.dataframe(frame, use_container_width=True, hide_index=True)
    safe_name = report_name.lower().replace(" ", "_")
    st.download_button(
        "Download CSV",
        data=csv_bytes(session, report_name),
        file_name=f"medisync_{safe_name}.csv",
        mime="text/csv",
    )
    st.caption("CSV export is available for all report types. PDF export is not included in this prototype.")