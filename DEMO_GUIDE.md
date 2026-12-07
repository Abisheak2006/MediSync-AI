# MediSync AI Demo Guide

## One-Minute Project Explanation

MediSync AI is a simulated medicine supply intelligence platform. It helps coordinators see where stock may run out, where batches may expire unused, and whether a safe transfer can cover a shortage before another purchase is proposed. All recommendations come from deterministic calculations over fictional facility and inventory records. The AI assistant only explains those results, and authorised people remain responsible for decisions.

## Presentation Story

**Problem:** A shortage at one facility can exist beside unused stock at another, while batches elsewhere may expire before use.

**Solution:** MediSync AI combines batch expiry, historical consumption, supplier lead time, facility safety stock, and simulated transport conditions to recommend a reviewable redistribution before procurement.

**What is distinct:** The transfer engine protects donor safety stock and checks recipient need, eligible batch expiry, travel time, recipient storage, and already approved commitments. Transfer approval does not change stock; only the explicit simulated completion step records the inventory change.

**Technical design:** Streamlit presents the workflows; SQLAlchemy stores the local SQLite dataset; independent Python engines calculate risk, expiry, redistribution, and procurement; Gemini explains structured outputs and falls back locally when unavailable.

## Judge Walkthrough

1. Open **Overview Dashboard** and point out the simulated-data banner and calculated facility, medicine, stock, risk, and expiry metrics.
2. Open **Healthcare Facilities** and show the five fictional locations and facility-level inventory summaries.
3. Open **Medicine Inventory** and filter for Paracetamol. The seeded scenario gives Facility A a low balance and Facility B a larger reserve.
4. Open **Stockout Prediction** and filter to Facility A / Paracetamol. Explain the 60-day baseline, supplier lead time, reorder point, and critical risk.
5. Open **Expiry Intelligence** and find Facility C's Amoxicillin batch due soon. Explain that projected unused quantity is an estimate, and expired batches are not transferable.
6. Open **Smart Redistribution**. Generate or review the recommendation from Facility B to Facility A. Read the eligible batch, transfer quantity, distance, and donor safety-stock reason.
7. Save the current recommendation, then approve it. Point out that inventory remains unchanged while the proposal is only approved.
8. Mark the approved transfer completed. Confirm that the donor batch decreases and the receiving facility receives a traceable simulated batch record.
9. Open **Procurement Planning**. Explain that only approved transfers reduce the projected procurement need; unapproved candidate transfers remain a separate option.
10. Open **AI Decision Assistant**, ask which medicine needs redistribution, and show whether Gemini or the local fallback supplied the explanation.
11. Open **Reports and Analytics**, select a report, and download the CSV export.

For a clean, repeatable presentation, use **Settings → Reset demo data** before beginning. The reset is destructive to the local MediSync database and requires confirmation.

## AI and ML Explanation

The current prediction is a 60-day moving-average baseline. It is not a trained or accuracy-validated machine-learning model. Scikit-learn is available in the dependency set, but the prototype intentionally avoids presenting synthetic history as proof of model quality. Gemini receives structured results calculated by the application and is instructed not to invent quantities, dates, facilities, or recommendations. Without an API key or when the API fails, a local rule-based response is used.

## Business Impact (Potential, Not Measured)

If connected to governed, reliable operational data and validated by authorised users, this workflow could help coordinators identify shortages earlier, reduce avoidable expiry, and evaluate safe redistribution before purchasing. This prototype has not measured real-world savings, shortage reduction, or patient impact.

## Limitations and Future Scope

Records and transportation assumptions are simulated. Forecasts are not validated on real histories. The local SQLite file is not durable multi-instance cloud storage. Future work includes time-aware forecast evaluation, real route and storage constraints, role-based approval, durable database hosting, and controlled integration with authorised facility systems.

## Likely Judge Questions

**Does the AI decide what to transfer?**
No. Deterministic Python functions calculate candidate transfers. Gemini is only asked to explain those results; the local rule-based service is the fallback.

**How do you prevent a donor from becoming short?**
Donor surplus subtracts expected use during supplier lead time, safety stock, and approved outgoing commitments. Approval rechecks those limits against current database records.

**How do you avoid transferring medicine near expiry?**
Expired batches are excluded. The candidate must have enough remaining shelf life for simulated transit plus expected recipient use of the proposed quantity.

**Is this an accurate prediction model?**
No accuracy claim is made. It is a moving-average baseline over synthetic history. Real operational evaluation would need authorised historical data and chronological validation.

**Does completing a transfer mean medicine moved?**
No. It records a simulated inventory transaction only. It does not arrange or verify physical transport.

**Is it deployed to real hospitals?**
No. This is a local hackathon prototype with fictional facilities and no real hospital connection.