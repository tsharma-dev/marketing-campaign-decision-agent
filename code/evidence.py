from data import connect, get_request


def _rows(connection, query, params=()):
    return [
        dict(row)
        for row in connection.execute(query, params).fetchall()
    ]


def retrieve_case_evidence(case_id):
    request = get_request(case_id)
    connection = connect()

    try:
        campaign_id = request["campaign_id"]

        scopes = _rows(
            connection,
            """
            SELECT *
            FROM case_scopes.case_scopes
            WHERE case_id = ?
            ORDER BY scope_id
            """,
            (case_id,),
        )

        ads = _rows(
            connection,
            """
            SELECT *
            FROM ads.ads
            WHERE campaign_id = ?
            ORDER BY ad_id
            """,
            (campaign_id,),
        )

        scope_ids = [row["scope_id"] for row in scopes]
        ad_ids = [row["ad_id"] for row in ads]

        if not scope_ids or not ad_ids:
            return {
                "request": request,
                "scopes": scopes,
                "ads": ads,
                "deliveries": [],
                "outcomes": [],
                "secondary": [],
                "ab_tests": [],
                "video_segments": [],
                "limits": [],
            }

        scope_marks = ",".join("?" for _ in scope_ids)
        ad_marks = ",".join("?" for _ in ad_ids)

        deliveries = _rows(
            connection,
            f"""
            SELECT d.*, a.campaign_id, a.ad_copy, a.cta,
                   a.media_path, a.ad_source, a.brand,
                   s.eligible, s.country, s.region, s.audience,
                   s.platform, s.channel, s.device, s.os,
                   s.language, s.age_band, s.max_spend_usd
            FROM delivery_report.delivery_report d
            JOIN ads.ads a ON a.ad_id = d.ad_id
            JOIN case_scopes.case_scopes s ON s.scope_id = d.scope_id
            WHERE s.case_id = ?
              AND a.campaign_id = ?
            ORDER BY d.delivery_date, d.delivery_id
            """,
            (case_id, campaign_id),
        )

        delivery_ids = [row["delivery_id"] for row in deliveries]

        outcomes = []
        secondary = []
        ab_tests = []
        video_segments = []

        if delivery_ids:
            delivery_marks = ",".join("?" for _ in delivery_ids)

            outcomes = _rows(
                connection,
                f"""
                SELECT *
                FROM outcome_reports.outcome_reports
                WHERE delivery_id IN ({delivery_marks})
                ORDER BY delivery_id, reported_on, report_id
                """,
                delivery_ids,
            )

            secondary = _rows(
                connection,
                f"""
                SELECT *
                FROM secondary_reports.secondary_reports
                WHERE delivery_id IN ({delivery_marks})
                ORDER BY delivery_id, reported_on, report_id
                """,
                delivery_ids,
            )

            # Experiment and video evidence must be available by the request cutoff.
            cutoff = request["as_of"]

            ab_tests = _rows(
                connection,
                f"""
                SELECT *
                FROM ab_tests.ab_tests
                WHERE delivery_id IN ({delivery_marks})
                  AND reported_on IS NOT NULL
                  AND reported_on <= ?
                ORDER BY comparison_id, arm_id, delivery_id
                """,
                delivery_ids + [cutoff],
            )

            video_segments = _rows(
                connection,
                f"""
                SELECT *
                FROM video_segment_metrics.video_segment_metrics
                WHERE delivery_id IN ({delivery_marks})
                  AND reported_on IS NOT NULL
                  AND reported_on <= ?
                ORDER BY delivery_id, segment_start_ms, segment_report_id
                """,
                delivery_ids + [cutoff],
            )

        limits = _rows(
            connection,
            f"""
            SELECT *
            FROM ad_limits.ad_limits
            WHERE scope_id IN ({scope_marks})
              AND ad_id IN ({ad_marks})
            ORDER BY scope_id, ad_id, effective_on, reported_on
            """,
            scope_ids + ad_ids,
        )

        return {
            "request": request,
            "scopes": scopes,
            "ads": ads,
            "deliveries": deliveries,
            "outcomes": outcomes,
            "secondary": secondary,
            "ab_tests": ab_tests,
            "video_segments": video_segments,
            "limits": limits,
        }

    finally:
        connection.close()
from datetime import date


def report_status_as_of(report, as_of):
    """
    Classify one report without selecting it as the authoritative snapshot.

    Returns:
        confirmed: numeric result available and settled by cutoff
        pending: not yet reported, not yet settled, or no numeric result
        unavailable: malformed or unusable report date
    """
    try:
        cutoff = date.fromisoformat(as_of)
    except (TypeError, ValueError):
        raise ValueError(f"Invalid decision cutoff: {as_of!r}")

    reported_on = report.get("reported_on")
    settles_on = report.get("settles_on")
    count = report.get("count")

    if not reported_on:
        return "unavailable"

    try:
        report_date = date.fromisoformat(reported_on)
    except (TypeError, ValueError):
        return "unavailable"

    if report_date > cutoff:
        return "pending"

    if settles_on:
        try:
            settlement_date = date.fromisoformat(settles_on)
        except (TypeError, ValueError):
            return "unavailable"

        if settlement_date > cutoff:
            return "pending"

    if count is None:
        return "pending"

    return "confirmed"


def qualifying_outcome_reports(evidence):
    """
    Return exact qualifying-event outcome reports with as-of status.
    Preserve all snapshots; do not aggregate or deduplicate them here.
    """
    request = evidence["request"]
    cutoff = request["as_of"]
    success_event = request["success_event"]

    results = []

    for report in evidence["outcomes"]:
        if report["event"] != success_event:
            continue

        if report["stage"] != "outcome":
            continue

        item = dict(report)
        item["as_of_status"] = report_status_as_of(item, cutoff)
        results.append(item)

    return results


def secondary_reports_as_of(evidence):
    """
    Return matching secondary reports with their as-of status.

    Window selection is deliberately deferred until we inspect
    campaign briefs and metric definitions.
    """
    request = evidence["request"]
    cutoff = request["as_of"]
    metric = request["secondary_metric"]

    results = []

    for report in evidence["secondary"]:
        if report["metric"] != metric:
            continue

        item = dict(report)

        # Adapt secondary report fields to the common status classifier.
        status_record = {
            "reported_on": item["reported_on"],
            "settles_on": item["settles_on"],
            "count": (
                item["numerator"]
                if item["numerator"] is not None
                and item["denominator"] is not None
                else None
            ),
        }

        item["as_of_status"] = report_status_as_of(
            status_record, cutoff
        )

        results.append(item)

    return results

def _outcome_report_kind(report):
    definition = (report.get("measurement_definition") or "").lower()

    if "operational dashboard" in definition or "rolling" in definition:
        return "excluded"

    if "planning" in definition:
        return "excluded"

    if (
        "signed" in definition
        or "final unique qualifying outcomes" in definition
        or "final attributed outcome" in definition
    ):
        return "authoritative"

    return "provisional"


def select_qualifying_outcomes(evidence):
    """
    Select one outcome report per delivery for the requested event.

    Rules:
    - Respect the case's as-of cutoff and settlement date.
    - Prefer the latest available authoritative report.
    - Otherwise retain the latest available numeric provisional snapshot.
    - Never add cumulative snapshots.
    - Exclude operational dashboards and planning attribution.
    - Preserve pending evidence when no numeric report is available.
    """
    request = evidence["request"]
    success_event = request["success_event"]
    cutoff = request["as_of"]

    grouped = {}

    for report in evidence["outcomes"]:
        if (
            report["event"] != success_event
            or report["stage"] != "outcome"
        ):
            continue

        grouped.setdefault(report["delivery_id"], []).append(dict(report))

    selected = []

    for delivery_id, reports in grouped.items():
        available = []
        pending = []

        for report in reports:
            # A report published after the decision cutoff
            # was not available to the decision-maker.
            if not report.get("reported_on"):
                continue

            try:
                report_date = date.fromisoformat(report["reported_on"])
                cutoff_date = date.fromisoformat(cutoff)
            except (TypeError, ValueError):
                continue

            if report_date > cutoff_date:
                continue

            report["as_of_status"] = report_status_as_of(report, cutoff)

            if report["as_of_status"] == "confirmed":
                kind = _outcome_report_kind(report)

                if kind != "excluded":
                    report["selection_kind"] = kind
                    available.append(report)

            elif report["as_of_status"] == "pending":
                pending.append(report)

        authoritative = [
            r for r in available
            if r["selection_kind"] == "authoritative"
        ]

        if authoritative:
            chosen = max(
                authoritative,
                key=lambda r: (r["reported_on"], r["report_id"])
            )
            chosen["selection_status"] = "confirmed"
            chosen["selection_reason"] = (
                "Latest available authoritative reconciliation or final report."
            )

        elif available:
            chosen = max(
                available,
                key=lambda r: (r["reported_on"], r["report_id"])
            )
            chosen["selection_status"] = "partial_window"
            chosen["selection_reason"] = (
                "Latest available numeric snapshot; no authoritative "
                "report was available by the decision cutoff."
            )

        elif pending:
            chosen = max(
                pending,
                key=lambda r: (r["reported_on"] or "", r["report_id"])
            )
            chosen["selection_status"] = "pending"
            chosen["selection_reason"] = (
                "No qualifying numeric outcome was available by the cutoff."
            )

        else:
            continue

        selected.append(chosen)

    return selected


def select_secondary_reports(evidence):
    """Select the latest report per delivery, metric, and window.

    A numeric report is confirmed by either its own explicit settlement
    date or an earlier null-valued settlement precursor for the same
    delivery, metric, and window. Never add or average snapshots.
    """
    from datetime import date

    request = evidence["request"]
    cutoff = date.fromisoformat(request["as_of"])
    requested_metric = request["secondary_metric"]
    grouped = {}

    for original in evidence["secondary"]:
        if original["metric"] != requested_metric:
            continue

        report = dict(original)
        reported_on = report.get("reported_on")
        if not reported_on:
            continue

        try:
            report_date = date.fromisoformat(reported_on)
        except (TypeError, ValueError):
            continue

        if report_date > cutoff:
            continue

        key = (
            report["delivery_id"],
            report["metric"],
            report["window_days"],
        )
        grouped.setdefault(key, []).append(report)

    selected = []
    for candidates in grouped.values():
        candidates.sort(
            key=lambda r: (r["reported_on"], r["report_id"])
        )
        chosen = candidates[-1]

        numerator = chosen.get("numerator")
        denominator = chosen.get("denominator")
        numeric_valid = (
            numerator is not None
            and denominator is not None
            and denominator > 0
            and 0 <= numerator <= denominator
        )

        chosen_date = date.fromisoformat(chosen["reported_on"])
        settlement = chosen.get("settles_on")
        confirmed = False
        reason = ""

        if not numeric_valid:
            reason = "Invalid or incomplete numeric measurement."
        elif settlement:
            try:
                settlement_date = date.fromisoformat(settlement)
                confirmed = settlement_date <= cutoff
                reason = (
                    "Valid numeric measurement explicitly settled by cutoff."
                    if confirmed
                    else "Settlement occurs after the decision cutoff."
                )
            except (TypeError, ValueError):
                reason = "Invalid settlement date."
        else:
            precursors = []
            for earlier in candidates[:-1]:
                if earlier.get("numerator") is not None:
                    continue
                precursor_settlement = earlier.get("settles_on")
                if not precursor_settlement:
                    continue
                try:
                    settlement_date = date.fromisoformat(
                        precursor_settlement
                    )
                    precursor_date = date.fromisoformat(
                        earlier["reported_on"]
                    )
                except (TypeError, ValueError):
                    continue

                if (
                    precursor_date < chosen_date
                    and settlement_date <= cutoff
                    and chosen_date >= settlement_date
                ):
                    precursors.append(
                        (settlement_date, earlier["report_id"])
                    )

            if precursors:
                settlement_date, precursor_id = max(precursors)
                confirmed = True
                reason = (
                    "Numeric report confirmed by earlier settlement "
                    f"precursor {precursor_id} (settled {settlement_date})."
                )
            else:
                reason = (
                    "No qualifying explicit settlement or settled "
                    "precursor exists by the decision cutoff."
                )

        chosen["selection_status"] = (
            "confirmed" if confirmed else "pending"
        )
        chosen["selection_reason"] = reason
        selected.append(chosen)

    return selected
