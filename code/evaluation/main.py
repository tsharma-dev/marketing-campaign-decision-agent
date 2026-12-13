import csv
import json
from pathlib import Path
from collections import Counter

ROOT = Path(__file__).resolve().parents[2]
OUTPUT = ROOT / "output.csv"
REQUESTS = ROOT / "dataset" / "marketing_requests.csv"
REPORT = Path(__file__).resolve().parent / "evaluation.md"

def load_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))

def parse_array(row, field, errors):
    try:
        value = json.loads(row[field])
        if not isinstance(value, list):
            errors.append(f'{row["case_id"]}: {field} is not an array')
            return []
        if any(not isinstance(x, dict) for x in value):
            errors.append(f'{row["case_id"]}: {field} contains a non-object')
            return []
        return value
    except Exception as exc:
        errors.append(f'{row["case_id"]}: invalid {field}: {exc}')
        return []

requests = load_csv(REQUESTS)
rows = load_csv(OUTPUT)
request_by_id = {r["case_id"]: r for r in requests}
row_by_id = {r["case_id"]: r for r in rows}

errors = []
verdicts = []
stats = Counter()

if len(rows) != len(requests):
    errors.append(f"Row count mismatch: output={len(rows)}, requests={len(requests)}")

if len(row_by_id) != len(rows):
    errors.append("Duplicate case IDs in output")

missing = sorted(set(request_by_id) - set(row_by_id))
unexpected = sorted(set(row_by_id) - set(request_by_id))
if missing:
    errors.append(f"Missing cases: {missing}")
if unexpected:
    errors.append(f"Unexpected cases: {unexpected}")

for case_id, request in request_by_id.items():
    row = row_by_id.get(case_id)
    if row is None:
        verdicts.append((case_id, "FAIL", "No output row"))
        continue

    case_errors = []
    allocations = parse_array(row, "allocations_json", case_errors)
    metrics = parse_array(row, "decision_metrics_json", case_errors)
    creatives = parse_array(row, "creative_recommendations_json", case_errors)
    comparisons = parse_array(row, "comparisons_json", case_errors)
    refs = parse_array(row, "evidence_refs_json", case_errors)

    budget = float(request.get("budget_usd") or 0)
    allocated = 0.0

    for a in allocations:
        amount = a.get("allocation_usd")
        if not isinstance(amount, (int, float)) or amount < 0:
            case_errors.append("Invalid allocation amount")
            continue
        allocated += amount
        if not a.get("ad_variant_id") or not a.get("scope", {}).get("scope_id"):
            case_errors.append("Allocation missing ad or scope ID")

    try:
        unallocated = float(row["unallocated_budget_usd"])
        if abs(allocated + unallocated - budget) > 0.011:
            case_errors.append(
                f"Budget mismatch: allocated {allocated} + unallocated "
                f"{unallocated} != budget {budget}"
            )
    except Exception:
        case_errors.append("Invalid unallocated budget")

    for metric in metrics:
        for key in ("primary", "secondary"):
            item = metric.get(key)
            if item is None:
                continue
            if item.get("status") not in (
                "confirmed", "pending", "unavailable",
                "partial_window", "projected"
            ):
                case_errors.append(f"Invalid {key} status")
        secondary = metric.get("secondary")
        if secondary and secondary.get("meets_limit") not in (True, False, None):
            case_errors.append("Invalid secondary meets_limit")

    for ref in refs:
        if not ref.get("source_id"):
            case_errors.append("Evidence reference missing source_id")

    for comparison in comparisons:
        if comparison.get("status") == "analyzed":
            if not comparison.get("comparison_id") or len(comparison.get("arms", [])) < 2:
                case_errors.append("Analyzed comparison missing ID or two arms")

    stats["cases"] += 1
    stats["allocations"] += len(allocations)
    stats["comparisons"] += len(comparisons)
    stats["creative_recommendations"] += len(creatives)
    stats["metric_rows"] += len(metrics)
    stats["evidence_refs"] += len(refs)

    if allocations:
        stats["cases_with_allocations"] += 1
    else:
        stats["cases_without_allocations"] += 1

    if case_errors:
        stats["failed_cases"] += 1
        verdicts.append((case_id, "FAIL", "; ".join(case_errors)))
    else:
        stats["passed_cases"] += 1
        reason = (
            "Structural and budget checks passed; no funded placement."
            if not allocations else
            "Structural and budget checks passed; funded placement present."
        )
        verdicts.append((case_id, "PASS", reason))

REPORT.parent.mkdir(parents=True, exist_ok=True)
with REPORT.open("w", encoding="utf-8", newline="\n") as f:
    f.write("# Evaluation report\n\n")
    f.write("## Scope and limitations\n\n")
    f.write(
        "This is a deterministic output audit of the locally generated CSV. "
        "It does not evaluate hidden model reasoning, API execution, or "
        "agent traces. PASS means structural and budget checks passed; it "
        "does not mean the marketing recommendation is substantively optimal.\n\n"
    )
    f.write("## Run summary\n\n")
    f.write(f"- Scored requests: {len(requests)}\n")
    f.write(f"- Output rows: {len(rows)}\n")
    f.write(f"- Cases passing structural checks: {stats['passed_cases']}\n")
    f.write(f"- Cases failing structural checks: {stats['failed_cases']}\n")
    f.write(f"- Cases with allocations: {stats['cases_with_allocations']}\n")
    f.write(f"- Cases without allocations: {stats['cases_without_allocations']}\n")
    f.write(f"- Allocation records: {stats['allocations']}\n")
    f.write(f"- Comparison records: {stats['comparisons']}\n")
    f.write(f"- Creative recommendations: {stats['creative_recommendations']}\n")
    f.write(f"- Decision metric rows: {stats['metric_rows']}\n")
    f.write(f"- Evidence references: {stats['evidence_refs']}\n\n")

    f.write("## Case verdicts\n\n")
    for case_id, verdict, reason in verdicts:
        f.write(f"- **{case_id} — {verdict}:** {reason}\n")

    f.write("\n## Global errors\n\n")
    if errors:
        for error in errors:
            f.write(f"- {error}\n")
    else:
        f.write("- None.\n")

print("Evaluation report:", REPORT)
print("Cases:", len(verdicts))
print("Passed:", stats["passed_cases"])
print("Failed:", stats["failed_cases"])
print("Allocations:", stats["allocations"])
print("Comparisons:", stats["comparisons"])
print("Global errors:", len(errors))
