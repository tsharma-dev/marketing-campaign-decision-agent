def evaluate_secondary_report(request, report):
    """Evaluate a selected secondary report without conflating math and evidence."""

    metric = request.get("secondary_metric")
    operator = request.get("secondary_operator")

    if report.get("metric") != metric:
        return {
            "status": "unavailable",
            "reason": "Report metric does not match the request.",
            "rate_pct": None,
            "numeric_meets_limit": None,
            "confirmed_pass": False,
        }

    try:
        limit = float(request["secondary_limit_pct"])
    except (TypeError, ValueError, KeyError):
        return {
            "status": "unavailable",
            "reason": "Request threshold is missing or invalid.",
            "rate_pct": None,
            "numeric_meets_limit": None,
            "confirmed_pass": False,
        }

    if operator not in ("<=", ">="):
        return {
            "status": "unavailable",
            "reason": f"Unsupported comparison operator: {operator!r}",
            "rate_pct": None,
            "numeric_meets_limit": None,
            "confirmed_pass": False,
        }

    numerator = report.get("numerator")
    denominator = report.get("denominator")

    try:
        numerator = float(numerator)
        denominator = float(denominator)
    except (TypeError, ValueError):
        return {
            "status": "unavailable",
            "reason": "Numerator or denominator is missing or nonnumeric.",
            "rate_pct": None,
            "numeric_meets_limit": None,
            "confirmed_pass": False,
        }

    if (
        denominator <= 0
        or numerator < 0
        or numerator > denominator
    ):
        return {
            "status": "unavailable",
            "reason": "Invalid numerator/denominator bounds.",
            "rate_pct": None,
            "numeric_meets_limit": None,
            "confirmed_pass": False,
        }

    rate_pct = numerator / denominator * 100

    if operator == "<=":
        meets = rate_pct <= limit
    else:
        meets = rate_pct >= limit

    evidence_status = report.get("selection_status", "pending")

    return {
        "status": evidence_status,
        "reason": "Numeric threshold evaluated independently of evidence status.",
        "rate_pct": rate_pct,
        "numeric_meets_limit": meets,
        "confirmed_pass": evidence_status == "confirmed" and meets,
        "operator": operator,
        "limit_pct": limit,
        "numerator": numerator,
        "denominator": denominator,
        "report_id": report.get("report_id"),
    }
