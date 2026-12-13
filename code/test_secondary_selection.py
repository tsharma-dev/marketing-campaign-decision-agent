from evidence import retrieve_case_evidence, select_secondary_reports

cases = [
    "case_85",
    "case_89",
    "case_128",
    "case_161",
    "case_189",
    "case_200",
    "case_209",
    "case_222",
    "case_302",
    "case_380",
    "case_399",
    "case_431",
    "case_437",
    "case_513",
    "case_561",
]

for case_id in cases:
    evidence = retrieve_case_evidence(case_id)
    selected = select_secondary_reports(evidence)

    print(f"\nCASE {case_id} | cutoff {evidence['request']['as_of']}")

    for report in selected:
        print(
            report["delivery_id"],
            report["report_id"],
            f"{report['numerator']}/{report['denominator']}",
            f"window={report['window_days']}d",
            f"status={report['selection_status']}",
        )
