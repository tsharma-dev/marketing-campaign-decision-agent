from data import connect, get_request, load_requests, table_counts

requests = load_requests()
print("Scored requests:", len(requests))
print("First case:", requests[0]["case_id"])
print("Last case:", requests[-1]["case_id"])

request = get_request("case_227")
print("\nBose regression request:", request["case_id"])
print("Objective:", request["objective"])
print("Evidence cutoff:", request["as_of"])

connection = connect()

try:
    print("\nDatabase table counts:")
    for table, count in table_counts(connection).items():
        print(f"{table}: {count}")
finally:
    connection.close()
