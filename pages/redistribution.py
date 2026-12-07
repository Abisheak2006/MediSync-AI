import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from sqlalchemy import select

from database.models import Facility, TransferProposal
from services.analytics_service import get_transfer_recommendations
from services.workflow_service import save_transfer_recommendations, update_transfer_status


def _show_active_proposals(session) -> None:
    proposals = list(session.scalars(select(TransferProposal).where(TransferProposal.status.in_(["Recommended", "Pending Approval", "Approved"])).order_by(TransferProposal.created_at.desc())))
    if not proposals:
        st.info("No saved transfer proposals. Generate recommendations to start the review workflow.")
        return
    st.markdown("#### Proposal review")
    st.caption("Approval reserves a proposal. Inventory changes only when an approved proposal is marked completed.")
    for proposal in proposals:
        with st.container(border=True):
            left, middle, right = st.columns([3, 1, 2])
            left.markdown(f"**{proposal.donor.name} → {proposal.recipient.name}**")
            left.write(f"{proposal.quantity} {proposal.medicine.unit} · {proposal.medicine.name} · batch {proposal.batch.batch_number if proposal.batch else 'unavailable'}")
            middle.metric("Status", proposal.status)
            right.write(f"{proposal.distance_km:.1f} km · {proposal.transit_days:.2f} transit days")
            right.caption(proposal.reason)
            controls = st.columns(3)
            if proposal.status == "Recommended":
                if controls[0].button("Submit for approval", key=f"submit-{proposal.id}"):
                    update_transfer_status(session, proposal.id, "Pending Approval")
                    session.commit()
                    st.rerun()
                if controls[1].button("Approve", key=f"approve-{proposal.id}"):
                    try:
                        update_transfer_status(session, proposal.id, "Approved")
                        session.commit()
                        st.success("Proposal approved; stock remains unchanged until completion.")
                        st.rerun()
                    except ValueError as error:
                        session.rollback()
                        st.error(str(error))
                if controls[2].button("Reject", key=f"reject-{proposal.id}"):
                    update_transfer_status(session, proposal.id, "Rejected")
                    session.commit()
                    st.rerun()
            elif proposal.status == "Pending Approval":
                if controls[0].button("Approve", key=f"approve-{proposal.id}"):
                    try:
                        update_transfer_status(session, proposal.id, "Approved")
                        session.commit()
                        st.success("Proposal approved; stock remains unchanged until completion.")
                        st.rerun()
                    except ValueError as error:
                        session.rollback()
                        st.error(str(error))
                if controls[1].button("Reject", key=f"reject-{proposal.id}"):
                    update_transfer_status(session, proposal.id, "Rejected")
                    session.commit()
                    st.rerun()
            elif proposal.status == "Approved":
                if controls[0].button("Mark completed", key=f"complete-{proposal.id}"):
                    try:
                        update_transfer_status(session, proposal.id, "Completed")
                        session.commit()
                        st.success("The simulated inventory transfer was recorded. No physical transfer is asserted.")
                        st.rerun()
                    except ValueError as error:
                        session.rollback()
                        st.error(str(error))


def render(session) -> None:
    st.title("Smart Redistribution")
    st.caption("The primary coordination engine compares lead-time shortage, donor safety stock, expiry, distance, transport, and recipient capacity.")
    recommendations = get_transfer_recommendations(session)
    recommendation_rows = [{
        "Donor facility": item.donor_facility,
        "Destination": item.recipient_facility,
        "Medicine": item.medicine,
        "Batch": item.batch_number,
        "Available surplus": item.available_surplus,
        "Recipient shortage": item.recipient_shortage,
        "Transfer units": item.recommended_quantity,
        "Expiry": item.expiry_date,
        "Distance km": round(item.distance_km, 1),
        "Transit days": round(item.transit_days, 2),
        "Reason": item.reason,
    } for item in recommendations]
    if recommendation_rows:
        st.dataframe(pd.DataFrame(recommendation_rows), use_container_width=True, hide_index=True)
        facility_map = {item.id: item for item in session.scalars(select(Facility))}
        route_figure = go.Figure()
        for item in recommendations:
            donor = facility_map[item.donor_facility_id]
            recipient = facility_map[item.recipient_facility_id]
            route_figure.add_trace(go.Scatter(
                x=[donor.longitude, recipient.longitude],
                y=[donor.latitude, recipient.latitude],
                mode="lines+markers",
                line={"color": "#087f82", "width": 2},
                marker={"size": 9, "color": ["#2b668e", "#087f82"]},
                text=[f"{donor.name} (donor)", f"{recipient.name} (recipient)"],
                hovertemplate="%{text}<extra></extra>",
                name=f"{item.medicine}: {item.donor_facility} to {item.recipient_facility}",
            ))
        route_figure.update_layout(
            title="Simulated facility transfer routes",
            xaxis_title="Longitude",
            yaxis_title="Latitude",
            height=330,
            margin=dict(l=8, r=8, t=45, b=8),
            paper_bgcolor="white",
            plot_bgcolor="white",
        )
        st.plotly_chart(route_figure, use_container_width=True)
        if st.button("Save current recommendations for review"):
            count = save_transfer_recommendations(session, recommendations)
            session.commit()
            st.success(f"Saved {count} new proposal(s). Existing active proposals were left unchanged.")
            st.rerun()
    else:
        st.info("No transfer currently satisfies all shortage, safety, expiry, and transport constraints.")
    _show_active_proposals(session)

    closed_proposals = list(
        session.scalars(
            select(TransferProposal)
            .where(TransferProposal.status.in_(["Completed", "Rejected"]))
            .order_by(TransferProposal.updated_at.desc())
            .limit(25)
        )
    )
    st.markdown("#### Closed proposal history")
    st.caption("Completed rows are simulated inventory records; they do not confirm a physical delivery.")
    if closed_proposals:
        st.dataframe(
            pd.DataFrame(
                [
                    {
                        "Closed at": item.updated_at,
                        "From": item.donor.name,
                        "To": item.recipient.name,
                        "Medicine": item.medicine.name,
                        "Batch": item.batch.batch_number if item.batch else "unavailable",
                        "Units": item.quantity,
                        "Status": item.status,
                        "Reason": item.reason,
                    }
                    for item in closed_proposals
                ]
            ),
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("No completed or rejected transfer proposals have been recorded.")