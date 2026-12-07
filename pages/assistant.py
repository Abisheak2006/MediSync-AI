import streamlit as st

from services.analytics_service import (
    get_expiry_analysis,
    get_procurement_recommendations,
    get_stockout_predictions,
    get_transfer_recommendations,
)
from services.gemini_service import build_ai_context, explain_decision


SUGGESTED_QUESTIONS = [
    "Which facility has the highest shortage risk?",
    "Which medicine should be redistributed first?",
    "Which batches may expire soon?",
    "What procurement should we review?",
    "What should the administrator prioritise today?",
]


def render(session) -> None:
    st.title("AI Decision Assistant")
    st.caption("Gemini explains deterministic application results; it does not calculate inventory decisions.")
    predictions = get_stockout_predictions(session)
    expiries = get_expiry_analysis(session)
    transfers = get_transfer_recommendations(session)
    procurement = get_procurement_recommendations(session)
    context = build_ai_context(predictions, expiries, transfers, procurement)
    if not __import__("os").getenv("GEMINI_API_KEY", "").strip():
        st.info("Gemini is not configured. The local rule-based explanation service is active.")
    st.warning("Simulated inventory decision support only. Recommendations require authorised human review and are not clinical advice.")

    if "assistant_messages" not in st.session_state:
        st.session_state.assistant_messages = []
    for message in st.session_state.assistant_messages:
        with st.chat_message(message["role"]):
            st.write(message["content"])
            if message.get("source"):
                st.caption(message["source"])

    selected_question = st.selectbox("Suggested question", ["Choose a question", *SUGGESTED_QUESTIONS])
    with st.form("assistant_question", clear_on_submit=True):
        question = st.text_input("Ask about current supply decisions", value="" if selected_question == "Choose a question" else selected_question)
        submit = st.form_submit_button("Ask")
        if submit:
            if not question.strip():
                st.error("Enter a question first.")
            else:
                answer, source = explain_decision(question.strip(), context)
                st.session_state.assistant_messages.extend([
                    {"role": "user", "content": question.strip()},
                    {"role": "assistant", "content": answer, "source": f"Explanation source: {source}"},
                ])
                st.rerun()

    with st.expander("Structured evidence supplied to the assistant"):
        st.json(context)