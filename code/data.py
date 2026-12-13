import csv
import sqlite3
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DATASET = ROOT / "dataset"

DATABASES = (
    "ads",
    "case_scopes",
    "delivery_report",
    "outcome_reports",
    "secondary_reports",
    "ad_limits",
    "ab_tests",
    "video_segment_metrics",
)


def load_requests():
    path = DATASET / "marketing_requests.csv"

    with path.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))

    if len(rows) != 500:
        raise ValueError(f"Expected 500 requests, found {len(rows)}")

    case_ids = [row["case_id"] for row in rows]

    if len(case_ids) != len(set(case_ids)):
        raise ValueError("Duplicate case IDs in marketing_requests.csv")

    return rows


def connect():
    connection = sqlite3.connect(":memory:")
    connection.row_factory = sqlite3.Row

    try:
        for database in DATABASES:
            path = DATASET / f"{database}.sqlite"

            if not path.exists():
                raise FileNotFoundError(path)

            connection.execute(
                f"ATTACH DATABASE ? AS {database}",
                (str(path.resolve()),),
            )

        return connection

    except Exception:
        connection.close()
        raise


def get_request(case_id):
    matches = [
        row for row in load_requests()
        if row["case_id"] == case_id
    ]

    if not matches:
        raise KeyError(f"Unknown scored case: {case_id}")

    return matches[0]


def table_counts(connection):
    counts = {}

    for database in DATABASES:
        tables = connection.execute(
            f"SELECT name FROM {database}.sqlite_master "
            "WHERE type = 'table' ORDER BY name"
        ).fetchall()

        for table in tables:
            name = table["name"]
            count = connection.execute(
                f'SELECT COUNT(*) FROM "{database}"."{name}"'
            ).fetchone()[0]

            counts[f"{database}.{name}"] = count

    return counts
