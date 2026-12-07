import streamlit as st

from data.sample_data import reset_demo_data
from database.connection import DATABASE_URL, DEFAULT_DATABASE_PATH
from services.gemini_service import gemini_is_configured


def render(session) -> None:
    st.title("Settings")
    st.caption("Application configuration and simulated-data controls.")
    st.subheader("Data source")
    st.write("Database: SQLite")
    st.code(DATABASE_URL if not DATABASE_URL.startswith("sqlite") else str(DEFAULT_DATABASE_PATH), language=None)
    st.write("All included facility, inventory, supplier, and consumption records are generated demonstration data. No patient information is collected.")

    st.subheader("AI configuration")
    configured = gemini_is_configured()
    st.write("Gemini API: Configured" if configured else "Gemini API: Not configured; local explanation fallback is available")
    st.caption("Configure GEMINI_API_KEY in Streamlit secrets or as an environment variable. The key is never displayed in this interface.")

    st.subheader("Demo data")
    st.warning("Resetting demo data removes current application records from this local SQLite database and restores the deterministic sample dataset.")
    confirmed = st.checkbox("I understand this will replace all local MediSync records", key="confirm_reset_demo")
    if st.button("Reset demo data", disabled=not confirmed):
        session.close()
        try:
            reset_demo_data()
            st.success("The simulated demo dataset has been restored.")
            st.rerun()
        except Exception as error:
            st.error(f"Demo data reset failed: {error}")

    st.subheader("Decision-support notice")
    st.info("MediSync AI is a hackathon demonstration using simulated data. It is not connected to healthcare facilities, does not move physical medicine, and does not provide clinical advice. All proposals require authorised human review.")