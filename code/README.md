# Campaign Decision Solution

## Requirements
- Python 3.10 or later.
- Python standard library only; no third-party dependencies.

## Setup
Extract this package into the challenge checkout. Preserve the `code/`
directory and keep the supplied `dataset/` directory beside it.

## Reproduce the local output
From the checkout root:

    py code/main.py

This reads the supplied request data and SQLite databases from `dataset/`
and writes `output.csv` to the checkout root.

## Run the local evaluator

    py code/evaluation/main.py

The evaluator checks output structure and budget arithmetic. It is not
the official HackerRank evaluator.

## Decision and comparison approach
The solution applies evidence cutoffs, outcome-report status, secondary
metric status, and ad-specific authorization checks before considering
allocations. It does not treat pending or partial-window evidence as
confirmed.

The final local run produced 106 comparison records, including ten
two-arm provisional reservation projections. These projections are
historical comparisons, not confirmed forecasts or booking authorizations.

## Recorded run and limitations
The output was generated locally. No successful Orchestrate API execution
has been verified. The recorded run has 500 local evaluator passes,
zero allocations, and USD 70,136 unallocated.

No API token counts, API charges, or local runtime measurements are
available. The evaluator does not prove recommendation quality,
complete evidence correctness, or API requirement compliance.

See `code/evaluation/evaluation.md`, `code/evaluation/usage_report.md`,
and `code/TRACE_LIMITATIONS.md`.
