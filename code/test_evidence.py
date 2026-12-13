from collections import Counter
from evidence import retrieve_case_evidence


case_id = "case_227"
evidence = retrieve_case_evidence(case_id)

print("CASE:", case_id)
print("AS OF:", evidence["request"]["as_of"])
print("CAMPAIGN:", evidence["request"]["campaign_id"])

for key in ["scopes", "ads", "deliveries", "outcomes", "secondary", "limits"]:
    print(f"{key.upper()}: {len(evidence[key])}")

print("\n=== SCOPE ELIGIBILITY ===")
for row in evidence["scopes"]:
    print(row["scope_id"], "eligible =", row["eligible"],
          "| region =", row["region"])

print("\n=== DELIVERY SUMMARY ===")
for row in evidence["deliveries"]:
    print(
        row["delivery_id"],
        "| ad =", row["ad_id"],
        "| scope =", row["scope_id"],
        "| date =", row["delivery_date"],
        "| spend =", row["spend_usd"],
    )

print("\n=== OUTCOME REPORT TYPES ===")
print(Counter(
    (row["event"], row["stage"], row["measurement_definition"])
    for row in evidence["outcomes"]
))

print("\n=== SECONDARY METRICS ===")
print(Counter(
    (row["metric"], row["window_days"])
    for row in evidence["secondary"]
))

print("\n=== LIMITS ===")
for row in evidence["limits"]:
    print(row)

print("\n=== OUTCOME REPORTS AFTER CUTOFF ===")
cutoff = evidence["request"]["as_of"]
for row in evidence["outcomes"]:
    if row["reported_on"] and row["reported_on"] > cutoff:
        print(row)

