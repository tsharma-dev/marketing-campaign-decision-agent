# Usage and Cost Report

## Execution method

The final submission output was generated locally using:
`py .\code\main.py`

The program processed all 500 requests and wrote `output.csv`.
No verified Orchestrate API execution or API token accounting is available.

## Final output

- Input requests processed: 500
- Output rows: 500
- Unique case IDs: 500
- Fallback rows: 0
- Allocations: 0
- Unallocated budget: $70,136
- Comparisons: 106
- Reservation projection comparisons: 10
- Malformed JSON cells: 0
- Non-array JSON cells: 0
- Duplicate case IDs: 0

## Evaluation

The local evaluator completed with:
- Cases: 500
- Passed: 500
- Failed: 0
- Global errors: 0

The independent CSV integrity audit also passed.

## Reservation projection treatment

Ten full-budget reservation cases include two-arm provisional historical projections.
Projected outcomes use the specified floor calculation. Signed terms are filtered by
effective date and booking budget. Secondary rates remain pending where settlement
evidence is absent. These projections do not authorize spending.

## Usage and cost limitations

- Orchestrate API calls: not verified
- Input/output tokens: unavailable
- API cost: unavailable
- Local execution time and compute cost: not measured

No token counts, API calls, or costs have been estimated or invented.

## Known limitations

- No rollout allocations were produced because the combined authorization,
  primary-evidence, and secondary-guardrail gates did not support them.
- Provisional reservation projections are not confirmed forecasts.
- Pending and partial-window evidence is not treated as settled.
- The local evaluator checks structural and budget constraints; it does not
  establish recommendation quality, complete evidence correctness, or official
  API compliance.
