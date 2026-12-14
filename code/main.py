import csv
import json
import re
import sys
from datetime import date
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(Path(__file__).resolve().parent))

from data import load_requests
from briefs import load_briefs, get_brief
from evidence import retrieve_case_evidence, select_qualifying_outcomes, select_secondary_reports
from authority import resolve_authority
from metrics import evaluate_secondary_report

HEADER = [
    "case_id", "allocations_json", "unallocated_budget_usd",
    "decision_metrics_json", "creative_recommendations_json",
    "comparisons_json", "evidence_refs_json", "rationale"
]


def number(value):
    try:
        if value is None or value == "":
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def clean_number(value):
    if value is None:
        return None
    rounded = round(float(value), 4)
    return int(rounded) if rounded.is_integer() else rounded


def compact(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def parse_signed_contribution_terms(req):
    question = req.get("question") or ""
    pattern = re.compile(
        r"signed contribution terms published and effective on "
        r"(\d{4}-\d{2}-\d{2}) are "
        r"\$(\d+(?:\.\d+)?) per qualifying unit for (ad_\d+) "
        r"and \$(\d+(?:\.\d+)?) for (ad_\d+)",
        re.I
    )
    match = pattern.search(question)
    if not match:
        return {}

    try:
        effective = date.fromisoformat(match.group(1))
        cutoff = date.fromisoformat(req["as_of"])
        terms = {
            match.group(3): float(match.group(2)),
            match.group(5): float(match.group(4)),
        }
    except (KeyError, TypeError, ValueError):
        return {}

    if effective > cutoff or len(terms) != 2:
        return {}
    if any(value <= 0 for value in terms.values()):
        return {}

    return terms



def parse_signed_reservation_terms(limits, req):
    """Extract current, effective-dated signed reservation contribution terms."""
    try:
        cutoff = date.fromisoformat(req["as_of"])
        budget = number(req.get("budget_usd"))
    except (KeyError, TypeError, ValueError):
        return {}

    if budget is None or budget <= 0:
        return {}

    pattern = re.compile(
        r"contribution is \$([0-9]+(?:\.[0-9]+)?) "
        r"per qualifying order",
        re.I
    )

    grouped = defaultdict(list)

    for record in limits:
        reason = record.get("reason") or ""
        match = pattern.search(reason)
        if not match:
            continue

        try:
            effective = date.fromisoformat(record["effective_on"])
            reported = date.fromisoformat(record["reported_on"])
            max_spend = number(record.get("max_spend_usd"))
            contribution = float(match.group(1))
        except (KeyError, TypeError, ValueError):
            continue

        if effective > cutoff or reported > cutoff:
            continue
        if max_spend is None or abs(max_spend - budget) > 0.01:
            continue
        if contribution <= 0:
            continue

        grouped[(record.get("scope_id"), record.get("ad_id"))].append({
            "contribution_per_order": contribution,
            "limit_id": record.get("limit_id"),
            "effective_on": record.get("effective_on"),
        })

    result = {}
    for key, records in grouped.items():
        if len(records) != 1:
            continue
        result[key] = records[0]

    return result

def source_ref(refs, source_id, detail):
    if source_id and all(x["source_id"] != source_id for x in refs):
        refs.append({"source_id": source_id, "detail": detail})


def build_case(req, briefs):
    evidence = retrieve_case_evidence(req["case_id"])
    scopes = evidence["scopes"]
    ads = evidence["ads"]
    deliveries = evidence["deliveries"]
    limits = evidence["limits"]
    primary_reports = select_qualifying_outcomes(evidence)
    secondary_reports = select_secondary_reports(evidence)

    delivery_by_id = {d["delivery_id"]: d for d in deliveries}
    ad_by_id = {a["ad_id"]: a for a in ads}
    scope_by_id = {s["scope_id"]: s for s in scopes}

    primary_by_pair = defaultdict(list)
    for report in primary_reports:
        delivery = delivery_by_id.get(report.get("delivery_id"))
        if delivery:
            primary_by_pair[(delivery["ad_id"], delivery["scope_id"])].append(report)

    secondary_by_pair = defaultdict(list)
    for report in secondary_reports:
        delivery = delivery_by_id.get(report.get("delivery_id"))
        if delivery:
            secondary_by_pair[(delivery["ad_id"], delivery["scope_id"])].append(report)

    budget = max(0.0, number(req.get("budget_usd")) or 0.0)
    metric_rows = []
    refs = []
    candidates = []
    signed_terms = parse_signed_contribution_terms(req)
    signed_term_notes = []

    for scope in scopes:
        for ad in ads:
            aid = ad["ad_id"]
            sid = scope["scope_id"]
            pair = (aid, sid)
            reports = primary_by_pair.get(pair, [])
            secondaries = secondary_by_pair.get(pair, [])
            relevant_deliveries = [
                d for d in deliveries
                if d["ad_id"] == aid and d["scope_id"] == sid
            ]
            if not reports and not secondaries and not relevant_deliveries:
                continue

            authority = resolve_authority(scope, aid, limits, req["as_of"])
            spend = sum(number(d.get("spend_usd")) or 0.0 for d in relevant_deliveries)

            numeric_counts = [number(r.get("count")) for r in reports]
            usable_counts = [v for v in numeric_counts if v is not None]
            outcome_count = sum(usable_counts) if usable_counts else None

            statuses = [r.get("selection_status", "unavailable") for r in reports]
            if not reports or not usable_counts:
                primary_status = "unavailable"
            elif all(s == "confirmed" for s in statuses) and len(usable_counts) == len(reports):
                primary_status = "confirmed"
            elif any(s == "partial_window" for s in statuses):
                primary_status = "partial_window"
            else:
                primary_status = "pending"

            objective = (req.get("objective") or "").lower()
            if objective in ("cost_per_outcome", "cpa", "cost_per_conversion"):
                primary_name = "cost_per_outcome"
                primary_value = spend / outcome_count if outcome_count and outcome_count > 0 else None
                primary_unit = "USD"
            elif objective in ("net_value", "revenue", "contribution", "profit"):
                primary_name = objective
                structured_unit_value = number(req.get("outcome_value_usd"))
                signed_unit_value = (
                    signed_terms.get(aid)
                    if structured_unit_value is None else None
                )
                unit_value = (
                    structured_unit_value
                    if structured_unit_value is not None
                    else signed_unit_value
                )
                primary_value = (
                    outcome_count * unit_value - spend
                    if outcome_count is not None and unit_value is not None
                    else None
                )
                primary_unit = "USD"

                if signed_unit_value is not None:
                    if outcome_count is not None:
                        signed_term_notes.append(
                            f"{aid}: {clean_number(outcome_count)} reported "
                            f"qualifying units at ${clean_number(signed_unit_value)} "
                            f"per unit, less ${clean_number(spend)} historical spend, "
                            f"gives provisional net contribution "
                            f"${clean_number(primary_value)} "
                            f"(primary evidence: {primary_status})."
                        )
                    else:
                        signed_term_notes.append(
                            f"{aid}: signed contribution term parsed, but no usable "
                            "qualifying-unit count was available."
                        )
            else:
                primary_name = req.get("success_event") or "qualifying_outcomes"
                primary_value = outcome_count
                primary_unit = "count"

            secondary_eval = None
            matching_secondary = [
                r for r in secondaries if r.get("metric") == req.get("secondary_metric")
            ]
            if matching_secondary:
                # Reports are distinct deliveries. Pool numerators and denominators,
                # but preserve pending status if any component is unsettled.
                nums = [number(r.get("numerator")) for r in matching_secondary]
                dens = [number(r.get("denominator")) for r in matching_secondary]
                valid = all(n is not None for n in nums) and all(
                    d is not None and d > 0 for d in dens
                )
                combined = dict(matching_secondary[-1])
                if valid:
                    combined["numerator"] = sum(nums)
                    combined["denominator"] = sum(dens)
                else:
                    combined["numerator"] = None
                    combined["denominator"] = None
                combined["selection_status"] = (
                    "confirmed"
                    if all(r.get("selection_status") == "confirmed" for r in matching_secondary)
                    else "pending"
                )
                secondary_eval = evaluate_secondary_report(req, combined)

            if secondary_eval is None:
                secondary_status = "unavailable"
                secondary_value = None
                secondary_meets = None
            else:
                secondary_status = secondary_eval["status"]
                secondary_value = secondary_eval.get("rate_pct")
                secondary_meets = (
                    secondary_eval.get("numeric_meets_limit")
                    if secondary_status == "confirmed" else None
                )

            metric_rows.append({
                "ad_variant_id": aid,
                "scope": {"scope_id": sid},
                "primary": {
                    "name": primary_name,
                    "value": clean_number(primary_value),
                    "unit": primary_unit,
                    "status": primary_status
                },
                "secondary": {
                    "name": req.get("secondary_metric"),
                    "value": clean_number(secondary_value),
                    "unit": "percent",
                    "status": secondary_status,
                    "operator": req.get("secondary_operator"),
                    "limit": clean_number(number(req.get("secondary_limit_pct"))),
                    "meets_limit": secondary_meets
                }
            })

            for r in reports:
                source_ref(refs, r.get("report_id"),
                           f"{aid} in {sid}: {r.get('event')} count {r.get('count')} status {r.get('selection_status')}.")
            for r in matching_secondary:
                source_ref(refs, r.get("report_id"),
                           f"{aid} in {sid}: {r.get('metric')} status {r.get('selection_status')}.")
            for limit_id in authority.get("active_limit_ids", []):
                source_ref(refs, limit_id, f"Current spend authority for {aid} in {sid}.")
            for d in relevant_deliveries:
                source_ref(refs, d.get("delivery_id"),
                           f"Historical delivery for {aid} in {sid}; spend {d.get('spend_usd')} USD.")

            # Unknown/pending guardrails are not silently treated as passes.
            primary_ok = primary_status == "confirmed" and primary_value is not None
            secondary_ok = (
                req.get("secondary_metric") in (None, "")
                or (secondary_status == "confirmed" and secondary_meets is True)
            )
            authority_ok = authority.get("status") == "authorized"
            cap = number(authority.get("cap_usd"))
            remaining = number(authority.get("remaining_capacity"))
            scope_cap = number(scope.get("max_spend_usd"))
            ceilings = [x for x in (cap, remaining, scope_cap, budget) if x is not None]
            ceiling = min(ceilings) if ceilings else 0.0

            if authority_ok and primary_ok and secondary_ok and ceiling > 0:
                candidates.append({
                    "ad": aid, "scope": sid, "value": primary_value,
                    "objective": objective, "ceiling": ceiling,
                    "primary_name": primary_name
                })

    # One conservative rollout winner. Do not duplicate a scope cap across ads.
    allocations = []
    remaining_budget = budget
    if candidates:
        if candidates[0]["objective"] in ("cost_per_outcome", "cpa", "cost_per_conversion"):
            ranked = sorted(candidates, key=lambda x: x["value"])
        else:
            ranked = sorted(candidates, key=lambda x: x["value"], reverse=True)

        chosen = ranked[0]
        amount = min(remaining_budget, chosen["ceiling"])
        if amount > 0:
            allocations.append({
                "ad_variant_id": chosen["ad"],
                "scope": {"scope_id": chosen["scope"]},
                "allocation_usd": clean_number(amount)
            })
            remaining_budget -= amount

    comparisons = []
    creative = []

    primary_by_delivery = {
        r.get("delivery_id"): r for r in primary_reports if r.get("delivery_id")
    }
    secondary_by_delivery = {
        r.get("delivery_id"): r for r in secondary_reports if r.get("delivery_id")
    }

    experiment_groups = defaultdict(list)
    for experiment in evidence.get("ab_tests", []):
        comparison_id = experiment.get("comparison_id")
        delivery_id = experiment.get("delivery_id")
        if comparison_id and delivery_id in delivery_by_id:
            experiment_groups[comparison_id].append(experiment)

    for comparison_id, arms in sorted(experiment_groups.items()):
        unique_arms = {}
        for arm in arms:
            if arm.get("arm_id") and arm.get("delivery_id"):
                unique_arms.setdefault(arm["arm_id"], arm)

        if len(unique_arms) < 2:
            continue

        results = []
        for arm_id, experiment in sorted(unique_arms.items()):
            delivery_id = experiment["delivery_id"]
            delivery = delivery_by_id[delivery_id]
            primary = primary_by_delivery.get(delivery_id)
            secondary = secondary_by_delivery.get(delivery_id)

            spend = number(delivery.get("spend_usd"))
            count = number(primary.get("count")) if primary else None
            cpa = (
                spend / count
                if spend is not None and count is not None and count > 0
                else None
            )

            rate = None
            secondary_status = "unavailable"
            if secondary:
                numerator = number(secondary.get("numerator"))
                denominator = number(secondary.get("denominator"))
                if numerator is not None and denominator is not None and denominator > 0:
                    rate = numerator / denominator * 100
                secondary_status = secondary.get("selection_status", "pending")

            results.append({
                "arm_id": arm_id,
                "delivery_id": delivery_id,
                "ad_id": delivery.get("ad_id"),
                "spend": spend,
                "count": count,
                "cpa": cpa,
                "primary_status": (
                    primary.get("selection_status", "unavailable")
                    if primary else "unavailable"
                ),
                "secondary_rate": rate,
                "secondary_status": secondary_status,
                "experiment": experiment,
                "primary_report": primary,
                "secondary_report": secondary
            })

        if len({x["delivery_id"] for x in results}) < 2:
            continue

        raw_changed = [
            x["experiment"].get("changed_element", "")
            for x in results
            if x["experiment"].get("changed_element")
        ]

        changed_text = " ".join(raw_changed).lower()

        if "added an opening line" in changed_text:
            changed = ["Opening line added to existing ad copy"]
        elif "planned comparison changed the presentation" in changed_text:
            changed = [
                "Presentation change; specific element not identified"
            ]
        else:
            changed = list(dict.fromkeys(raw_changed))
        held = list(dict.fromkeys(
            x["experiment"].get("held_fixed")
            for x in results if x["experiment"].get("held_fixed")
        ))

        finding_parts = []
        for result in results:
            label = (
                f"{result['arm_id']} ({result['ad_id']}, "
                f"{result['delivery_id']})"
            )
            if result["cpa"] is not None:
                finding_parts.append(
                    f"{label}: {clean_number(result['count'])} reported outcomes, "
                    f"${clean_number(result['spend'])} spend, observed CPA "
                    f"${clean_number(result['cpa'])}."
                )
            else:
                finding_parts.append(f"{label}: primary CPA unavailable.")

            if result["secondary_rate"] is not None:
                finding_parts.append(
                    f"{req.get('secondary_metric')} rate "
                    f"{clean_number(result['secondary_rate'])}% "
                    f"({result['secondary_status']})."
                )
            else:
                finding_parts.append(
                    f"{req.get('secondary_metric')} is "
                    f"{result['secondary_status']} or has no usable rate."
                )

            if result["primary_report"]:
                source_ref(
                    refs,
                    result["primary_report"].get("report_id"),
                    f"Experiment {comparison_id}, {result['arm_id']}: primary report."
                )
            if result["secondary_report"]:
                source_ref(
                    refs,
                    result["secondary_report"].get("report_id"),
                    f"Experiment {comparison_id}, {result['arm_id']}: secondary report."
                )

        primary_statuses = [x["primary_status"] for x in results]
        secondary_statuses = [x["secondary_status"] for x in results]

        primary_label = (
            "confirmed" if all(x == "confirmed" for x in primary_statuses)
            else "partial_window" if any(x == "partial_window" for x in primary_statuses)
            else "pending" if any(x == "pending" for x in primary_statuses)
            else "unavailable"
        )
        secondary_label = (
            "confirmed" if all(x == "confirmed" for x in secondary_statuses)
            else "pending" if any(x == "pending" for x in secondary_statuses)
            else "unavailable"
        )

        finding_parts.append(
            f"Evidence classification: primary={primary_label}; "
            f"guardrail={secondary_label}. This is not a settled winner."
        )

        comparisons.append({
            "status": "analyzed",
            "comparison_id": comparison_id,
            "arms": [x["arm_id"] for x in results],
            "varied": changed,
            "held_fixed": held,
            "finding": " ".join(finding_parts)
        })


    # Provisional full-budget reservation projections. These are comparisons,
    # not spend authorizations; the existing allocation gates remain unchanged.
    reservation_notes = []
    reservation_terms = parse_signed_reservation_terms(limits, req)

    if (req.get("objective") or "").lower() == "net_value" and reservation_terms:
        terms_by_scope = defaultdict(list)
        for (term_scope, term_ad), term in reservation_terms.items():
            terms_by_scope[term_scope].append((term_ad, term))

        incentive = number(req.get("incentive_cost_usd"))
        incentive = incentive if incentive is not None else 0.0

        for reservation_scope, term_pairs in sorted(terms_by_scope.items()):
            if len(term_pairs) != 2:
                continue

            arm_details = []
            valid_comparison = True

            for term_ad, term in sorted(term_pairs):
                pair = (term_ad, reservation_scope)
                arm_deliveries = [
                    d for d in deliveries
                    if d.get("ad_id") == term_ad
                    and d.get("scope_id") == reservation_scope
                ]

                # Do not combine multiple historical deliveries or scopes.
                if len(arm_deliveries) != 1:
                    valid_comparison = False
                    break

                delivery = arm_deliveries[0]
                historical_spend = number(delivery.get("spend_usd"))
                arm_primary = primary_by_pair.get(pair, [])
                counts = [number(r.get("count")) for r in arm_primary]
                counts = [v for v in counts if v is not None]

                if historical_spend is None or historical_spend <= 0 or not counts:
                    valid_comparison = False
                    break

                historical_count = sum(counts)
                primary_statuses = [
                    r.get("selection_status", "unavailable")
                    for r in arm_primary
                ]
                if all(x == "confirmed" for x in primary_statuses):
                    arm_primary_status = "confirmed"
                elif any(x == "partial_window" for x in primary_statuses):
                    arm_primary_status = "partial_window"
                else:
                    arm_primary_status = "pending"

                reservation_price = budget
                projected_count = int(
                    reservation_price * historical_count / historical_spend
                )
                contribution = term["contribution_per_order"]
                projected_net = (
                    projected_count * (contribution - incentive)
                    - reservation_price
                )

                arm_secondary = [
                    r for r in secondary_by_pair.get(pair, [])
                    if r.get("metric") == req.get("secondary_metric")
                ]
                nums = [number(r.get("numerator")) for r in arm_secondary]
                dens = [number(r.get("denominator")) for r in arm_secondary]
                valid_secondary = (
                    bool(arm_secondary)
                    and all(x is not None for x in nums)
                    and all(x is not None and x > 0 for x in dens)
                )

                if valid_secondary:
                    denominator = sum(dens)
                    secondary_rate = sum(nums) / denominator * 100
                    secondary_status = (
                        "confirmed"
                        if all(
                            r.get("selection_status") == "confirmed"
                            for r in arm_secondary
                        )
                        else "pending"
                    )
                else:
                    secondary_rate = None
                    secondary_status = (
                        "pending" if arm_secondary else "unavailable"
                    )

                arm_details.append({
                    "ad_variant_id": term_ad,
                    "delivery_id": delivery.get("delivery_id"),
                    "reservation_price_usd": clean_number(reservation_price),
                    "estimated_cost_usd": clean_number(reservation_price),
                    "available_for_test_usd": clean_number(budget),
                    "fits_budget": reservation_price <= budget,
                    "historical_spend_usd": clean_number(historical_spend),
                    "historical_outcomes": clean_number(historical_count),
                    "projected_outcomes": projected_count,
                    "primary_status": arm_primary_status,
                    "signed_contribution_per_order_usd": clean_number(contribution),
                    "incentive_per_order_usd": clean_number(incentive),
                    "projected_net_value_usd": clean_number(projected_net),
                    "secondary_metric": req.get("secondary_metric"),
                    "secondary_rate_pct": clean_number(secondary_rate),
                    "secondary_status": secondary_status,
                    "secondary_operator": req.get("secondary_operator"),
                    "secondary_limit_pct": clean_number(
                        number(req.get("secondary_limit_pct"))
                    ),
                    "secondary_meets_limit": (
                        secondary_rate <= number(req.get("secondary_limit_pct"))
                        if secondary_rate is not None
                        and req.get("secondary_operator") == "<="
                        else (
                            secondary_rate >= number(req.get("secondary_limit_pct"))
                            if secondary_rate is not None
                            and req.get("secondary_operator") == ">="
                            else None
                        )
                    )
                })

                source_ref(
                    refs,
                    term.get("limit_id"),
                    f"Effective signed reservation contribution term for {term_ad} in {reservation_scope}."
                )
                source_ref(
                    refs,
                    delivery.get("delivery_id"),
                    f"Historical reservation projection basis for {term_ad} in {reservation_scope}."
                )
                for report in arm_primary:
                    source_ref(
                        refs,
                        report.get("report_id"),
                        f"Historical outcome count for {term_ad} in {reservation_scope}; status {report.get('selection_status')}."
                    )
                for report in arm_secondary:
                    source_ref(
                        refs,
                        report.get("report_id"),
                        f"Historical guardrail evidence for {term_ad} in {reservation_scope}; status {report.get('selection_status')}."
                    )

            if not valid_comparison or len(arm_details) != 2:
                continue

            ranked_arms = sorted(
                arm_details,
                key=lambda x: x["projected_net_value_usd"],
                reverse=True
            )
            leader = ranked_arms[0]
            runner_up = ranked_arms[1]

            if leader["projected_net_value_usd"] <= 0:
                finding = (
                    "Neither reservation alternative has positive projected net value; "
                    "the full booking budget should remain uncommitted."
                )
            else:
                finding = (
                    f"{leader['ad_variant_id']} has the higher provisional projected "
                    f"net value by ${clean_number(leader['projected_net_value_usd'] - runner_up['projected_net_value_usd'])}. "
                    "This is a historical projection, not a confirmed forecast or booking authorization."
                )

            comparisons.append({
                "status": "proposed",
                "comparison_id": f"reservation-projection-{reservation_scope}",
                "arms": [x["ad_variant_id"] for x in arm_details],
                "arm_details": arm_details,
                "varied": [
                    "Reservation ad variant and its signed contribution per qualifying order."
                ],
                "held_fixed": [
                    "Full reservation budget and price",
                    "Historical scope-specific delivery spend and outcome basis",
                    "Per-order incentive",
                    "Requested secondary guardrail"
                ],
                "estimated_cost_usd": clean_number(budget),
                "available_for_test_usd": clean_number(budget),
                "fits_budget": True,
                "finding": finding,
                "decision_rule": (
                    "Project outcomes as floor(reservation price * historical outcomes / "
                    "historical ad spend); calculate projected net after per-order incentive "
                    "and reservation price. Do not authorize booking unless the required "
                    "secondary evidence is settled and all spend authority conditions pass."
                )
            })

            reservation_notes.append(
                f"Reservation comparison for {reservation_scope}: {finding} "
                "Secondary evidence remains pending unless explicitly settled by the cutoff; "
                "the projection does not authorize spending."
            )

    brief = get_brief(req.get("campaign_id"), briefs) or ""
    rationale_parts = []
    rationale_parts.extend(reservation_notes)
    if allocations:
        a = allocations[0]
        rationale_parts.append(
            f"Allocate ${a['allocation_usd']} to {a['ad_variant_id']} in "
            f"{a['scope']['scope_id']}; it has current ad-specific authority "
            "and confirmed primary and secondary evidence."
        )
    else:
        rationale_parts.append(
            "No rollout allocation is supported by the combined evidence, "
            "current ad-specific spend authority, and confirmed guardrail."
        )
    rationale_parts.append(
        f"${clean_number(remaining_budget)} remains unallocated. "
        "Pending or partial-window reports are not treated as confirmed."
    )

    # Explicitly surface when signed contribution terms occur only in the
    # request text and are not structured in the request fields.
    if (req.get("objective") or "").lower() == "net_value" and not req.get("outcome_value_usd"):
        if signed_terms:
            rationale_parts.extend(signed_term_notes)
            rationale_parts.append(
                "Signed per-ad terms were parsed from the request and are "
                "effective by the decision cutoff. These are provisional "
                "historical comparisons, not forecasts of the next spend block. "
                "Partial-window outcomes remain unconfirmed."
            )
        else:
            rationale_parts.append(
                "The request does not provide a structured outcome_value_usd, "
                "and no valid effective-dated per-ad signed contribution terms "
                "could be parsed; net value is unavailable."
            )

    if not limits:
        rationale_parts.append(
            "No ad-specific limit records were retrieved; scope eligibility "
            "and scope budget alone do not establish spend authority."
        )

    return {
        "case_id": req["case_id"],
        "allocations_json": compact(allocations),
        "unallocated_budget_usd": clean_number(remaining_budget),
        "decision_metrics_json": compact(metric_rows),
        "creative_recommendations_json": compact(creative),
        "comparisons_json": compact(comparisons),
        "evidence_refs_json": compact(refs),
        "rationale": " ".join(rationale_parts)
    }


def run(output_path=None):
    requests = load_requests()
    briefs = load_briefs()
    output_path = Path(output_path or ROOT / "output.csv")
    rows = []
    for i, req in enumerate(requests, 1):
        try:
            rows.append(build_case(req, briefs))
        except Exception as exc:
            # Preserve exactly one output row per request, with explicit
            # conservative fallback rather than silently dropping a case.
            budget = max(0.0, number(req.get("budget_usd")) or 0.0)
            rows.append({
                "case_id": req["case_id"],
                "allocations_json": "[]",
                "unallocated_budget_usd": clean_number(budget),
                "decision_metrics_json": "[]",
                "creative_recommendations_json": "[]",
                "comparisons_json": "[]",
                "evidence_refs_json": "[]",
                "rationale": f"Conservative fallback: case processing error {type(exc).__name__}: {exc}"
            })
        if i % 50 == 0:
            print(f"Processed {i}/{len(requests)}")

    with output_path.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=HEADER, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)

    print(f"Wrote {len(rows)} rows to {output_path}")
    return rows


if __name__ == "__main__":
    run()
