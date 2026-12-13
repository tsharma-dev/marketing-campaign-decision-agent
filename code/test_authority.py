import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from authority import classify_limit_reason, resolve_authority


def scope(eligible=1, cap=100):
    return {
        "scope_id": "scope_test",
        "eligible": eligible,
        "max_spend_usd": cap,
    }


def limit(limit_id, ad_id, cap, reason, effective="2026-05-10", reported="2026-05-10", remaining=None):
    return {
        "limit_id": limit_id,
        "scope_id": "scope_test",
        "ad_id": ad_id,
        "max_spend_usd": cap,
        "remaining_capacity": remaining,
        "effective_on": effective,
        "reported_on": reported,
        "reason": reason,
    }


CUTOFF = "2026-05-22"


def test_backup_capacity_is_authorized():
    reason = "Approved local backup capacity."
    result = resolve_authority(
        scope(),
        "ad_1",
        [limit("L1", "ad_1", 62, reason)],
        CUTOFF,
    )
    assert result["authorization_status"] == "authorized"
    assert result["authorization_type"] == "approved_backup_capacity"
    assert result["cap_usd"] == 62


def test_dealer_capacity_is_authorized_with_its_ceiling():
    reason = "The dealer can support $50 of additional spend in this window."
    result = resolve_authority(
        scope(cap=70),
        "ad_76",
        [limit("L1", "ad_76", 50, reason)],
        CUTOFF,
    )
    assert result["authorization_status"] == "authorized"
    assert result["authorization_type"] == "approved_dealer_capacity"
    assert result["cap_usd"] == 50


def test_stock_capacity_is_authorized_with_its_ceiling():
    reason = "The available stock supports only $30 of additional spend for this version in the scope."
    result = resolve_authority(
        scope(cap=75),
        "ad_69",
        [limit("L1", "ad_69", 30, reason)],
        CUTOFF,
    )
    assert result["authorization_status"] == "authorized"
    assert result["authorization_type"] == "approved_stock_capacity"
    assert result["cap_usd"] == 30


def test_wrong_market_creative_zero_blocks_only_that_ad():
    reason = "The creative names the other market's parlour."
    result = resolve_authority(
        scope(),
        "ad_71",
        [limit("L1", "ad_71", 0, reason)],
        CUTOFF,
    )
    assert result["status"] == "blocked"
    assert result["authorization_status"] == "blocked"


def test_operational_zero_blocks_line():
    reason = "Updated operations approval for local stock and capacity."
    result = resolve_authority(
        scope(),
        "ad_1",
        [limit("L1", "ad_1", 0, reason)],
        CUTOFF,
    )
    assert result["status"] == "blocked"


def test_other_ads_zero_does_not_block_this_ad():
    reason = "The dealer on this route has no remaining eligible appointments."
    result = resolve_authority(
        scope(),
        "ad_76",
        [
            limit("L1", "ad_75", 0, reason),
            limit(
                "L2",
                "ad_76",
                50,
                "The dealer can support $50 of additional spend in this window.",
            ),
        ],
        CUTOFF,
    )
    assert result["status"] == "authorized"
    assert result["cap_usd"] == 50


def test_signed_trafficking_handoff_is_a_restriction_not_spend_authority():
    reason = (
        "Signed trafficking handoff for both trial variants in this placement. "
        "The training-story slot needs the forward-facing outdoor running footage "
        "with the training caption."
    )
    result = resolve_authority(
        scope(),
        "ad_200",
        [limit("L1", "ad_200", 150, reason)],
        CUTOFF,
    )
    assert result["authorization_status"] == "unknown"
    assert result["restrictions"]


def test_superseded_preliminary_spec_does_not_authorize_spend():
    reason = (
        "Preliminary slot spec superseded by the signed handoff. "
        "The fit placement requires a side-on view."
    )
    result = resolve_authority(
        scope(),
        "ad_200",
        [limit("L1", "ad_200", 150, reason)],
        CUTOFF,
    )
    assert result["authorization_status"] == "unknown"


def test_future_authorization_is_not_current():
    result = resolve_authority(
        scope(),
        "ad_1",
        [
            limit(
                "L1",
                "ad_1",
                100,
                "Current signed spend clearance for this placement.",
                effective="2026-05-25",
                reported="2026-05-22",
            )
        ],
        CUTOFF,
    )
    assert result["status"] == "future"
    assert result["authorization_status"] == "future"


def test_ineligible_scope_blocks():
    result = resolve_authority(
        scope(eligible=0),
        "ad_1",
        [limit("L1", "ad_1", 50, "Current signed spend clearance for this placement.")],
        CUTOFF,
    )
    assert result["status"] == "blocked"
    assert result["scope_status"] == "blocked"


def test_unknown_remaining_capacity_stays_unknown():
    result = resolve_authority(
        scope(),
        "ad_1",
        [
            limit(
                "L1",
                "ad_1",
                62,
                "Approved local backup capacity.",
                remaining=None,
            )
        ],
        CUTOFF,
    )
    assert result["cap_usd"] == 62
    assert result["remaining_capacity"] is None


def test_finance_terms_do_not_authorize_spend():
    reason = "Signed account finance terms. Contribution per qualifying order."
    result = resolve_authority(
        scope(),
        "ad_1",
        [limit("L1", "ad_1", 135, reason)],
        CUTOFF,
    )
    assert result["authorization_status"] == "unknown"
    assert result["finance_limit_ids"] == ["L1"]


def test_indivisible_booking_is_marked_fixed():
    reason = "Signed indivisible booking for the next flight. No partial placement."
    result = resolve_authority(
        scope(),
        "ad_1",
        [limit("L1", "ad_1", 80, reason)],
        CUTOFF,
    )
    assert result["authorization_status"] == "authorized"
    assert result["fixed_booking"] is True
    assert result["cap_usd"] == 80


def test_classifier_distinguishes_creative_block_from_authority():
    result = classify_limit_reason(
        "The creative names the other market's parlour.",
        0,
    )
    assert result["creative_blocked"] is True
    assert result["spend_authority"] == "unknown"


def test_classifier_does_not_mark_signed_handoff_as_spend_authority():
    result = classify_limit_reason(
        "Signed trafficking handoff. Use the approved supplied asset and caption.",
        150,
    )
    assert result["spend_authority"] == "unknown"
    assert result["creative_restriction"] is True

def test_positive_updated_operations_approval_authorizes_capacity():
    rows = [
        limit(
            "L1",
            "ad_1",
            150,
            "Provisional allocation before review of Soundgear Clips stock.",
            effective="2026-07-09",
            reported="2026-07-09",
        ),
        limit(
            "L2",
            "ad_1",
            150,
            "Updated operations approval for Soundgear Clips stock. Availability is local and cannot be transferred.",
            effective="2026-07-14",
            reported="2026-07-14",
        ),
        limit(
            "L3",
            "ad_1",
            150,
            "Next release for Soundgear Clips stock.",
            effective="2026-07-19",
            reported="2026-07-15",
        ),
    ]

    result = resolve_authority(
        scope(cap=150),
        "ad_1",
        rows,
        "2026-07-16",
    )

    assert result["authorization_status"] == "authorized"
    assert result["authorization_type"] == "approved_operational_capacity"
    assert result["cap_usd"] == 150
    assert result["active_limit_ids"] == ["L2"]
    assert "L3" in result["future_limit_ids"]


def test_updated_operations_zero_overrides_provisional_quote():
    rows = [
        limit(
            "L1",
            "ad_1",
            150,
            "Provisional allocation before review of stock.",
            effective="2026-05-08",
            reported="2026-05-08",
        ),
        limit(
            "L2",
            "ad_1",
            0,
            "Updated operations approval for stock. Availability is local and cannot be transferred.",
            effective="2026-05-13",
            reported="2026-05-13",
        ),
    ]

    result = resolve_authority(
        scope(cap=150),
        "ad_1",
        rows,
        "2026-05-14",
    )

    assert result["status"] == "blocked"
    assert result["authorization_status"] == "blocked"



def test_later_matcha_signoff_replaces_earlier_oolong_instruction():
    rows = [
        limit(
            "L1", "ad_101", 135,
            "The earlier pickup brief requested a single Da Hong Pao cup.",
            effective="2026-07-20",
            reported="2026-07-20",
        ),
        limit(
            "L2", "ad_101", 135,
            "The current pickup card must show both matcha presentations together, including the green-topped cup. Single-serve oolong artwork is excluded from this placement.",
            effective="2026-07-23",
            reported="2026-07-23",
        ),
    ]

    result = resolve_authority(
        scope(),
        "ad_101",
        rows,
        "2026-07-24",
    )

    assert result["authorization_status"] == "unknown"
    assert result["restriction_limit_ids"] == ["L2"]
    assert len(result["restrictions"]) == 1
    assert "both matcha presentations" in result["restrictions"][0]


def test_later_live_booth_signoff_replaces_graphic_only_instruction():
    rows = [
        limit(
            "L1", "ad_21", 135,
            "The initial order called for a graphic-only creative for mute autoplay.",
            effective="2026-12-07",
            reported="2026-12-07",
        ),
        limit(
            "L2", "ad_21", 116,
            "Talent window for the live postal booth is cleared. Keep both the physical Postal Service sign and the presenter's purple gift message board visible in the cut. The animated-only card is not in this booking.",
            effective="2026-12-10",
            reported="2026-12-10",
        ),
    ]

    result = resolve_authority(
        scope(),
        "ad_21",
        rows,
        "2026-12-11",
    )

    assert result["authorization_status"] == "unknown"
    assert result["restriction_limit_ids"] == ["L2"]
    assert len(result["restrictions"]) == 1
    assert "physical Postal Service sign" in result["restrictions"][0]


def test_future_live_booth_revision_does_not_replace_current_silent_graphic():
    rows = [
        limit(
            "L1", "ad_21", 135,
            "The initial request was for the live postal booth cut.",
            effective="2026-12-07",
            reported="2026-12-07",
        ),
        limit(
            "L2", "ad_21", 135,
            "Use the silent graphic cut. During the first second, show the gift promise and the Cadbury Secret Santa search line. A live performer opening is outside this booking.",
            effective="2026-12-10",
            reported="2026-12-10",
        ),
        limit(
            "L3", "ad_21", 135,
            "Talent clearance for the live booth returns at the later creative review.",
            effective="2026-12-12",
            reported="2026-12-12",
        ),
    ]

    result = resolve_authority(
        scope(),
        "ad_21",
        rows,
        "2026-12-11",
    )

    assert result["restriction_limit_ids"] == ["L2"]
    assert len(result["restrictions"]) == 1
    assert "silent graphic cut" in result["restrictions"][0]
    assert "L3" in result["future_limit_ids"]

def test_revised_placement_clearance_replaces_signed_cap_when_effective():
    rows = [
        limit(
            "L1", "ad_01", 91,
            "Provisional clearance before the placement review.",
            effective="2026-01-22",
            reported="2026-01-22",
        ),
        limit(
            "L2", "ad_01", 81,
            "Signed placement clearance for the current rollout.",
            effective="2026-01-26",
            reported="2026-01-26",
        ),
        limit(
            "L3", "ad_01", 42,
            "Revised placement clearance after the next inventory check.",
            effective="2026-01-28",
            reported="2026-01-28",
        ),
    ]

    before_revision = resolve_authority(
        scope(), "ad_01", rows, "2026-01-27"
    )
    on_revision = resolve_authority(
        scope(), "ad_01", rows, "2026-01-28"
    )

    assert before_revision["cap_usd"] == 81
    assert before_revision["active_limit_ids"] == ["L2"]
    assert before_revision["future_limit_ids"] == ["L3"]

    assert on_revision["cap_usd"] == 42
    assert on_revision["active_limit_ids"] == ["L3"]


def test_revised_placement_clearance_is_not_used_before_effective_date():
    rows = [
        limit(
            "L1", "ad_13", 62,
            "Signed placement clearance for the current rollout.",
            effective="2026-06-01",
            reported="2026-06-01",
        ),
        limit(
            "L2", "ad_13", 57,
            "Revised placement clearance after the next inventory check.",
            effective="2026-06-03",
            reported="2026-06-03",
        ),
    ]

    result = resolve_authority(
        scope(), "ad_13", rows, "2026-06-02"
    )

    assert result["cap_usd"] == 62
    assert result["active_limit_ids"] == ["L1"]
    assert result["future_limit_ids"] == ["L2"]


def test_revised_clearance_reported_after_cutoff_is_not_used():
    rows = [
        limit(
            "L1", "ad_13", 62,
            "Signed placement clearance for the current rollout.",
            effective="2026-06-01",
            reported="2026-06-01",
        ),
        limit(
            "L2", "ad_13", 57,
            "Revised placement clearance after the next inventory check.",
            effective="2026-06-02",
            reported="2026-06-04",
        ),
    ]

    result = resolve_authority(
        scope(), "ad_13", rows, "2026-06-03"
    )

    assert result["cap_usd"] == 62
    assert result["active_limit_ids"] == ["L1"]
    assert "L2" in result["future_limit_ids"]

