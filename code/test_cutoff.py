from evidence import (
    retrieve_case_evidence,
    qualifying_outcome_reports,
    secondary_reports_as_of,
)

case_id = "case_227"
evidence = retrieve_case_evidence(case_id)

print("=== QUALIFYING OUTCOME REPORTS AS OF", evidence["request"]["as_of"], "===")

for row in qualifying_outcome_reports(evidence):
    print(
        row["report_id"],
        "| delivery =", row["delivery_id"],
        "| count =", row["count"],
        "| reported =", row["reported_on"],
        "| settles =", row["settles_on"],
        "| status =", row["as_of_status"],
        "| definition =", row["measurement_definition"],
    )

print("\n=== SECONDARY REPORTS AS OF", evidence["request"]["as_of"], "===")

for row in secondary_reports_as_of(evidence):
    print(
        row["report_id"],
        "| metric =", row["metric"],
        "| numerator =", row["numerator"],
        "| denominator =", row["denominator"],
        "| window =", row["window_days"],
        "| status =", row["as_of_status"],
    )
