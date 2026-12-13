from evidence import retrieve_case_evidence, select_qualifying_outcomes

cases = [
    "case_54",
    "case_63",
    "case_71",
    "case_164",
    "case_323",
    "case_376",
    "case_380",
    "case_429",
    "case_406",
]

for case_id in cases:
    evidence = retrieve_case_evidence(case_id)
    selected = select_qualifying_outcomes(evidence)

    print(f"\nCASE {case_id} | cutoff {evidence['request']['as_of']}")

    for report in selected:
        print(
            report["delivery_id"],
            report["report_id"],
            "count=", report["count"],
            "status=", report["selection_status"],
            "|", report["selection_reason"]
        )
