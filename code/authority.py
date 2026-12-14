def _as_dict(row):
    return dict(row) if not isinstance(row, dict) else row


def _valid_by_cutoff(record, cutoff):
    effective = record.get("effective_on")
    reported = record.get("reported_on")
    return bool(effective and reported and effective <= cutoff and reported <= cutoff)


def _is_future(record, cutoff):
    effective = record.get("effective_on")
    reported = record.get("reported_on")
    return bool(
        (effective and effective > cutoff)
        or (reported and reported > cutoff)
    )


def _latest_date_key(record):
    return (
        record.get("effective_on") or "",
        record.get("reported_on") or "",
    )


def classify_limit_reason(reason, max_spend_usd=None):
    text = (reason or "").lower()
    zero_cap = max_spend_usd is not None and float(max_spend_usd) == 0

    result = {
        "spend_authority": "unknown",
        "operational_status": "none",
        "capacity_ceiling": False,
        "creative_restriction": False,
        "creative_blocked": False,
        "finance_terms": False,
        "experiment_terms": False,
        "indivisible_booking": False,
        "explicitly_superseded": False,
    }

    # Spend authorization: explicit, current approval language only.
    if "approved local backup capacity" in text:
        result["spend_authority"] = "approved_backup_capacity"

    elif "the dealer can support" in text and "additional spend" in text:
        result["spend_authority"] = "approved_dealer_capacity"
        result["capacity_ceiling"] = True

    elif "available stock supports only" in text and "additional spend" in text:
        result["spend_authority"] = "approved_stock_capacity"
        result["capacity_ceiling"] = True

    elif any(term in text for term in (
        "current signed spend clearance",
        "current approved ceiling",
        "placement approval for this variant and segment",
        "signed placement clearance for the current rollout",
        "signed northeast rollout clearance",
        "operations cleared up to",
        "revised placement clearance after the next inventory check",
    )):
        result["spend_authority"] = "authorized"

    elif "signed indivisible booking" in text:
        result["spend_authority"] = "authorized"
        result["indivisible_booking"] = True

    elif any(term in text for term in (
        "earlier provisional booking quote",
        "earlier provisional allocation limit",
        "provisional clearance before the placement review",
        "provisional allocation before",
        "provisional accelerated quote",
        "preliminary slot spec",
        "working draft",
        "unsigned version",
        "initial quote",
    )):
        result["spend_authority"] = "provisional"

    # Supersession applies to the spend/slot assumption, not automatically
    # to every creative detail in the same record.
    if (
        "preliminary slot spec superseded by the signed handoff" in text
        or "the signed quote supersedes it" in text
        or "replaced by the signed" in text
        or "not approved for the current booking" in text
        or "not approved at the current cutoff" in text
    ):
        result["explicitly_superseded"] = True
        result["spend_authority"] = "superseded"

    # Operational status and capacity constraints.
    if "updated operations approval" in text:
        result["operational_status"] = (
            "blocked" if zero_cap else "approved_capacity"
        )
        result["capacity_ceiling"] = True

        if not zero_cap:
            result["spend_authority"] = "approved_operational_capacity"

    elif any(term in text for term in (
        "no remaining eligible appointments",
        "no remaining capacity",
    )):
        result["operational_status"] = "blocked" if zero_cap else "capacity_reference"

    elif any(term in text for term in (
        "next release",
        "local capacity",
        "inventory",
        "stock",
    )):
        result["operational_status"] = (
            "blocked" if zero_cap else "capacity_reference"
        )

    if zero_cap and any(term in text for term in (
        "creative names the other market",
        "other market's parlour",
        "creative mismatch",
        "wrong market",
    )):
        result["creative_blocked"] = True
        result["creative_restriction"] = True

    # Explicit creative/trafficking requirements.
    if any(term in text for term in (
        "signed trafficking handoff",
        "only cleared render",
        "only approved",
        "artwork",
        "creative",
        "caption",
        "cta",
        "must show",
        "must use",
        "must run",
        "keep the copy",
        "unchanged",
        "excluded",
        "no alternate",
        "not permitted",
        "cannot use",
        "single image",
        "graphic-only",
        "full image",
        "crop",
        "the creative names the other market",
    )):
        result["creative_restriction"] = True

    if any(term in text for term in (
        "signed account finance terms",
        "contribution per qualifying order",
        "contribution per order",
        "next-cycle finance revision",
    )):
        result["finance_terms"] = True

    if any(term in text for term in (
        "test slot",
        "per arm",
        "review days",
        "assigned users",
        "available per arm",
        "accelerated quote",
        "standard costs",
        "mutually exclusive",
    )):
        result["experiment_terms"] = True

    # Additional creative restrictions found in the real dataset.
    if any(term in text for term in (
        "cost ownership",
        "team, project or key-level ownership",
        "low-commitment learn more",
        "da hong pao with cap only",
        "single served cocoa-topped cup",
        "two served drinks",
        "matcha hero",
        "exactly one image",
        "real hand holding",
        "dark-red case",
        "visible camera cutout",
        "silent graphic cut",
        "first second",
        "gift promise",
        "secret santa search line",
        "single da hong pao cup",
        "both matcha presentations",
        "green-topped cup",
        "caption-only placement",
        "no attached image or video",
        "physical postal service sign",
        "purple gift message board",
        "animated-only card",
    )):
        result["creative_restriction"] = True

    # Mark earlier assumptions as supersession candidates.
    if any(term in text for term in (
        "first quote was for",
        "mock-up initially used",
        "initial request was for",
        "preliminary quote assumed",
        "earlier pickup brief requested",
        "initial order called for",
    )):
        result["explicitly_superseded"] = True

    return result


def _classify_reason(reason):
    classified = classify_limit_reason(reason)
    return (
        classified["spend_authority"],
        classified["creative_restriction"],
    )


def resolve_authority(
    scope,
    ad_id,
    limits,
    as_of,
    require_ad_limit=True,
):
    scope = _as_dict(scope)
    limits = [_as_dict(row) for row in limits]

    result = {
        "scope_id": scope.get("scope_id"),
        "ad_id": ad_id,
        "status": "unknown",
        "scope_status": "unknown",
        "authorization_status": "unknown",
        "authorization_type": None,
        "cap_usd": None,
        "scope_cap_usd": scope.get("max_spend_usd"),
        "remaining_capacity": None,
        "fixed_booking": False,
        "active_limit_ids": [],
        "restriction_limit_ids": [],
        "restrictions": [],
        "operational_limit_ids": [],
        "finance_limit_ids": [],
        "experiment_limit_ids": [],
        "future_limit_ids": [],
        "excluded_limit_ids": [],
        "unknown_limit_ids": [],
        "reason": "",
    }

    eligible = scope.get("eligible")

    if eligible in (0, False, "0"):
        result.update(
            status="blocked",
            scope_status="blocked",
            authorization_status="blocked",
            reason="Scope is explicitly ineligible.",
        )
        return result

    if eligible not in (1, True, "1"):
        result["reason"] = "Scope eligibility is unknown."
        return result

    result["scope_status"] = "eligible"

    matching = [
        row for row in limits
        if row.get("scope_id") == scope.get("scope_id")
        and row.get("ad_id") == ad_id
    ]

    if not matching:
        result["status"] = (
            "unknown" if require_ad_limit
            else "scope_eligible_unverified"
        )
        result["reason"] = "No ad-specific limit record exists."
        return result

    current = []
    for row in matching:
        if _is_future(row, as_of):
            result["future_limit_ids"].append(row.get("limit_id"))
        elif not _valid_by_cutoff(row, as_of):
            result["excluded_limit_ids"].append(row.get("limit_id"))
        else:
            current.append(row)

    if not current:
        if result["future_limit_ids"]:
            result.update(
                status="future",
                authorization_status="future",
                reason="Matching records exist, but none is valid by cutoff.",
            )
        else:
            result["reason"] = "No matching record is valid by cutoff."
        return result

    classified = []
    for row in current:
        dimensions = classify_limit_reason(
            row.get("reason"),
            row.get("max_spend_usd"),
        )
        classified.append((row, dimensions))

        if (
            dimensions["creative_restriction"]
            and not dimensions["explicitly_superseded"]
        ):
            result["restriction_limit_ids"].append(row.get("limit_id"))
            result["restrictions"].append(row.get("reason"))

        if dimensions["operational_status"] != "none":
            result["operational_limit_ids"].append(row.get("limit_id"))

        if dimensions["finance_terms"]:
            result["finance_limit_ids"].append(row.get("limit_id"))

        if dimensions["experiment_terms"]:
            result["experiment_limit_ids"].append(row.get("limit_id"))

        if (
            dimensions["spend_authority"] == "unknown"
            and not dimensions["finance_terms"]
            and not dimensions["experiment_terms"]
            and dimensions["operational_status"] == "none"
            and not dimensions["creative_restriction"]
        ):
            result["unknown_limit_ids"].append(row.get("limit_id"))

    # Explicit creative or operational zero-capacity blockers.
    blockers = [
        (row, dimensions)
        for row, dimensions in classified
        if (
            dimensions["creative_blocked"]
            or (
                dimensions["operational_status"] == "blocked"
                and row.get("max_spend_usd") is not None
                and float(row["max_spend_usd"]) == 0
            )
        )
    ]

    if blockers:
        result.update(
            status="blocked",
            authorization_status="blocked",
            reason="A current creative or operational blocker applies to this ad and scope.",
        )
        result["active_limit_ids"] = [
            row.get("limit_id") for row, _ in blockers
        ]
        return result

    # Select current spend-authority records. Superseded preliminary
    # assumptions cannot authorize spend.
    spend_rows = [
        (row, dimensions)
        for row, dimensions in classified
        if dimensions["spend_authority"] in (
            "authorized",
            "approved_backup_capacity",
            "approved_dealer_capacity",
            "approved_stock_capacity",
            "approved_operational_capacity",
            "provisional",
        )
    ]

    signed_rows = [
        item for item in spend_rows
        if item[1]["spend_authority"] != "provisional"
    ]

    if signed_rows:
        spend_rows = signed_rows

    if not spend_rows:
        result["reason"] = (
            "Current records exist, but none establishes spend authorization."
        )
        return result

    latest_key = max(_latest_date_key(row) for row, _ in spend_rows)
    latest_rows = [
        (row, dimensions)
        for row, dimensions in spend_rows
        if _latest_date_key(row) == latest_key
    ]

    caps = [
        float(row["max_spend_usd"])
        for row, _ in latest_rows
        if row.get("max_spend_usd") is not None
    ]

    if caps:
        result["cap_usd"] = min(caps)

    capacities = [
        float(row["remaining_capacity"])
        for row, _ in latest_rows
        if row.get("remaining_capacity") is not None
    ]
    if capacities:
        result["remaining_capacity"] = min(capacities)

    result["active_limit_ids"] = [
        row.get("limit_id") for row, _ in latest_rows
    ]

    authority_types = {
        dimensions["spend_authority"]
        for _, dimensions in latest_rows
    }

    result["authorization_status"] = (
        "provisional" if authority_types == {"provisional"} else "authorized"
    )

    if "approved_backup_capacity" in authority_types:
        result["authorization_type"] = "approved_backup_capacity"
    elif "approved_dealer_capacity" in authority_types:
        result["authorization_type"] = "approved_dealer_capacity"
    elif "approved_stock_capacity" in authority_types:
        result["authorization_type"] = "approved_stock_capacity"
    elif "approved_operational_capacity" in authority_types:
        result["authorization_type"] = "approved_operational_capacity"
    elif "authorized" in authority_types:
        result["authorization_type"] = "signed_or_current_approval"
    else:
        result["authorization_type"] = "provisional"

    result["fixed_booking"] = any(
        dimensions["indivisible_booking"]
        for _, dimensions in latest_rows
    )

    result["status"] = (
        "authorized_with_restrictions"
        if result["restrictions"]
        else result["authorization_status"]
    )

    result["reason"] = (
        "Spend authority found. Apply scope, budget, creative, "
        "operational and booking constraints separately."
    )

    return result
