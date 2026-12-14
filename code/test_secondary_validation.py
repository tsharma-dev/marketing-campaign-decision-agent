from evidence import retrieve_case_evidence, select_secondary_reports
from data import load_requests

errors = []
pending_count = 0
confirmed_count = 0

for request in load_requests():
    evidence = retrieve_case_evidence(request["case_id"])

    for report in select_secondary_reports(evidence):
        status = report["selection_status"]
        numerator = report["numerator"]
        denominator = report["denominator"]

        if status == "pending":
            pending_count += 1
            if numerator is not None and denominator is not None:
                errors.append(
                    (request["case_id"], report["report_id"],
                     "Pending report unexpectedly has two numeric values")
                )

        elif status == "confirmed":
            confirmed_count += 1

            if (
                numerator is None
                or denominator is None
                or denominator <= 0
                or numerator < 0
                or numerator > denominator
            ):
                errors.append(
                    (request["case_id"], report["report_id"],
                     "Invalid confirmed rate")
                )

        else:
            errors.append(
                (request["case_id"], report["report_id"],
                 f"Unexpected status: {status}")
            )

print("Confirmed secondary reports:", confirmed_count)
print("Pending secondary reports:", pending_count)
print("Validation errors:", len(errors))

for error in errors[:30]:
    print(error)
