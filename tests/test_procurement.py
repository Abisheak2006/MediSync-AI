import pytest

from core.procurement import calculate_procurement


def test_procurement_subtracts_demand_and_counts_approved_supply():
    result = calculate_procurement(
        current_usable_stock=100,
        average_daily_demand=3,
        supplier_lead_time_days=5,
        safety_stock=10,
        target_coverage_days=20,
        approved_incoming_transfers=8,
        approved_outgoing_commitments=5,
        incoming_procurement=4,
    )
    assert result.reorder_point == 25
    assert result.projected_available_at_delivery == 92
    assert result.target_stock == 70
    assert result.suggested_purchase_quantity == 0


def test_procurement_quantity_and_urgency():
    result = calculate_procurement(5, 3, 5, 10, target_coverage_days=20)
    assert result.projected_available_at_delivery == 0
    assert result.suggested_purchase_quantity == 70
    assert result.urgency == "Urgent"


def test_zero_demand_and_negative_values():
    result = calculate_procurement(0, 0, 7, 0)
    assert result.suggested_purchase_quantity == 0
    assert result.urgency == "None"
    with pytest.raises(ValueError):
        calculate_procurement(-1, 1, 1, 1)