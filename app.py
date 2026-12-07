from pathlib import Path

import streamlit as st
from sqlalchemy import func, select

from data.sample_data import seed_demo_data
from database.connection import SessionLocal, initialize_database
from database.models import Facility
from pages import (
    assistant,
    expiry,
    facilities,
    inventory,
    overview,
    procurement,
    redistribution,
    reports,
    settings,
    stockout,
)


st.set_page_config(
    page_title="MediSync AI | Supply Intelligence",
    page_icon="M",
    layout="wide",
    initial_sidebar_state="expanded",
)


def load_styles() -> None:
    stylesheet = Path(__file__).parent / "assets" / "styles.css"
    st.markdown(f"<style>{stylesheet.read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)


def ensure_demo_data() -> None:
    initialize_database()
    with SessionLocal() as session:
        facility_count = session.scalar(select(func.count()).select_from(Facility)) or 0
        if facility_count == 0:
            seed_demo_data(session)
            session.commit()


load_styles()
ensure_demo_data()

PAGES = {
    "Overview Dashboard": overview.render,
    "Healthcare Facilities": facilities.render,
    "Medicine Inventory": inventory.render,
    "Stockout Prediction": stockout.render,
    "Expiry Intelligence": expiry.render,
    "Smart Redistribution": redistribution.render,
    "Procurement Planning": procurement.render,
    "AI Decision Assistant": assistant.render,
    "Reports and Analytics": reports.render,
    "Settings": settings.render,
}

with st.sidebar:
    st.markdown("<div class='brand-mark'>M</div>", unsafe_allow_html=True)
    st.markdown("<div class='brand-title'>MediSync <span>AI</span></div>", unsafe_allow_html=True)
    st.caption("SUPPLY INTELLIGENCE")
    st.divider()
    selected_page = st.radio("Workspace", list(PAGES), label_visibility="collapsed")
    st.divider()
    st.markdown("<div class='sidebar-status'><span class='status-dot'></span> Demo environment</div>", unsafe_allow_html=True)
    st.caption("Simulated facilities and inventory only")

st.markdown(
    "<div class='topline'><span>MEDICINE SUPPLY NETWORK</span><span>SIMULATED DATA · HUMAN REVIEW REQUIRED</span></div>",
    unsafe_allow_html=True,
)
session = SessionLocal()
try:
    PAGES[selected_page](session)
finally:
    session.close()