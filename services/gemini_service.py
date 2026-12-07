import json
import os


def get_runtime_setting(name: str, default: str = "") -> str:
    environment_value = os.getenv(name, "").strip()
    if environment_value:
        return environment_value
    try:
        import streamlit as st

        secret_value = st.secrets.get(name, default)
    except Exception:
        return default
    return str(secret_value).strip() if secret_value is not None else default


def gemini_is_configured() -> bool:
    return bool(get_runtime_setting("GEMINI_API_KEY"))


def build_ai_context(predictions, expiries, transfers, procurement) -> dict:
    high_risk = [
        {
            "facility": row["facility"],
            "medicine": row["medicine"],
            "risk": row["risk_level"],
            "usable_stock": row["usable_stock"],
            "average_daily_demand": round(row["average_daily_demand"], 2),
            "days_remaining": None if row["days_remaining"] == float("inf") else round(row["days_remaining"], 1),
            "stockout_date": row["stockout_date"].isoformat() if row["stockout_date"] else None,
            "basis": row["forecast_basis"],
        }
        for row in predictions
        if row["risk_level"] in {"Critical", "High"}
    ]
    near_expiry = [
        {
            "facility": row["facility"],
            "medicine": row["medicine"],
            "batch": row["batch_number"],
            "days_to_expiry": row["days_to_expiry"],
            "quantity_at_risk": row["at_risk_quantity"],
        }
        for row in expiries
        if row["is_usable"] and row["days_to_expiry"] <= 30 and row["at_risk_quantity"] > 0
    ]
    transfer_data = [
        {
            "donor": item.donor_facility,
            "recipient": item.recipient_facility,
            "medicine": item.medicine,
            "batch": item.batch_number,
            "quantity": item.recommended_quantity,
            "distance_km": round(item.distance_km, 1),
            "transit_days": round(item.transit_days, 2),
            "reason": item.reason,
            "expected_benefit": item.expected_benefit,
        }
        for item in transfers
    ]
    procurement_data = [
        {
            "facility": row["facility"],
            "medicine": row["medicine"],
            "suggested_quantity": row["suggested_purchase_quantity"],
            "urgency": row["urgency"],
            "explanation": row["explanation"],
        }
        for row in procurement
        if row["suggested_purchase_quantity"] > 0
    ]
    return {
        "data_source": "simulated demonstration inventory; no patient records",
        "forecasting_note": "60-day moving-average baseline, not a clinically validated prediction",
        "high_stockout_risk": high_risk,
        "near_expiry_batches": near_expiry,
        "safe_transfer_recommendations": transfer_data,
        "procurement_recommendations": procurement_data,
        "human_review_required": True,
    }


def local_explanation(question: str, context: dict) -> str:
    normalized = question.lower()
    risks = context["high_stockout_risk"]
    transfers = context["safe_transfer_recommendations"]
    expiries = context["near_expiry_batches"]
    procurement = context["procurement_recommendations"]

    if any(word in normalized for word in ("shortage", "stockout", "risk", "run out")):
        if not risks:
            answer = "No critical or high stockout risks are present in the current calculated results."
        else:
            top = sorted(risks, key=lambda row: row["days_remaining"] if row["days_remaining"] is not None else float("inf"))[:3]
            answer = "Highest calculated stockout risks: " + "; ".join(
                f"{item['facility']} {item['medicine']}: {item['risk']} risk, {item['usable_stock']} units, "
                f"about {item['days_remaining']} days remaining"
                for item in top
            ) + "."
    elif any(word in normalized for word in ("redistribut", "transfer", "donor", "surplus")):
        answer = (
            "Safe transfer candidates: " + "; ".join(
                f"{item['donor']} to {item['recipient']}: {item['quantity']} units of {item['medicine']} "
                f"from batch {item['batch']} ({item['distance_km']} km)"
                for item in transfers[:4]
            ) + "."
            if transfers else "No safe, feasible transfer candidates were returned by the redistribution engine."
        )
    elif any(word in normalized for word in ("expir", "wast", "batch")):
        answer = (
            "Near-expiry batches with projected unused units: " + "; ".join(
                f"{item['facility']} {item['medicine']} batch {item['batch']}: "
                f"{item['quantity_at_risk']} units, {item['days_to_expiry']} days"
                for item in expiries[:5]
            ) + "."
            if expiries else "No usable batches with projected unused stock expiring within 30 days were found."
        )
    elif any(word in normalized for word in ("procure", "purchase", "order")):
        answer = (
            "Calculated procurement items: " + "; ".join(
                f"{item['facility']} {item['medicine']}: {item['suggested_quantity']} units ({item['urgency']})"
                for item in procurement[:5]
            ) + "."
            if procurement else "No positive procurement quantities are currently calculated."
        )
    else:
        priorities = []
        if risks:
            priorities.append(f"review {len(risks)} high or critical stockout risks")
        if transfers:
            priorities.append(f"review {len(transfers)} safe redistribution candidates before purchasing")
        if expiries:
            priorities.append(f"prioritise {len(expiries)} near-expiry batches using FEFO")
        answer = "Recommended review priorities: " + "; ".join(priorities) + "." if priorities else "No urgent actions were identified in the current calculated results."

    return answer + " These are simulated decision-support estimates; authorised human review is required."


def explain_decision(question: str, context: dict) -> tuple[str, str]:
    api_key = get_runtime_setting("GEMINI_API_KEY")
    if not api_key:
        return local_explanation(question, context), "Local fallback"

    prompt = (
        "You are an explanation layer for MediSync AI, a simulated medicine supply-chain demonstration. "
        "Use only the JSON facts supplied below. Never invent or recalculate quantities, dates, facilities, "
        "risks, or recommendations. If the facts do not answer the question, say so. Explain uncertainty and "
        "state that an authorised human must review recommendations.\n\n"
        f"Question: {question}\n\nStructured calculation results:\n{json.dumps(context, ensure_ascii=True)}"
    )
    try:
        from google import genai

        client = genai.Client(api_key=api_key)
        response = client.models.generate_content(
            model=get_runtime_setting("GEMINI_MODEL", "gemini-2.5-flash"),
            contents=prompt,
        )
        text = (response.text or "").strip()
        if text:
            return text, "Gemini"
    except Exception:
        pass
    return local_explanation(question, context), "Local fallback (Gemini unavailable)"