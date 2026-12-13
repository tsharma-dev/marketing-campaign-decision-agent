# Marketing Campaign Decision-Support Prototype

A deterministic Python prototype built for a marketing campaign budget-allocation challenge. It reads campaign requests, briefs and SQLite evidence; evaluates performance and guardrail evidence as of each request's cutoff; checks ad-specific spending authority; and emits a structured decision record for each case.

> **Project status: working prototype / incomplete foundation.** This repository documents what was implemented and validated, not a finished autonomous marketing agent. The submitted run produced no budget allocations and no creative recommendations. Read [Current results and limitations](#current-results-and-limitations) before interpreting the evaluator result.

## What this project does

For each request, the pipeline:

1. Loads the request from `marketing_requests.csv` and its campaign brief.
2. Retrieves campaign ads, eligible scopes, delivery history, primary outcome reports, secondary guardrail reports, ad limits, A/B-test records and video-segment records from the supplied SQLite databases.
3. Selects and classifies evidence using the request's `as_of` cutoff, report/settlement status and measurement definitions.
4. Evaluates primary metrics and, where requested, secondary metric thresholds.
5. Resolves ad-specific spending authority from the applicable limit records. Scope eligibility or a scope-level budget is not treated as sufficient authorization by itself.
6. Creates a conservative allocation candidate only when the primary evidence is confirmed, any required secondary guardrail is confirmed and passes, spending authority is explicitly authorized, and a positive ceiling exists.
7. Produces A/B comparison summaries and a limited set of provisional historical reservation projections. These are analysis outputs, not spend authorizations or forecasts.
8. Writes one CSV row per request, with JSON-encoded arrays for allocations, metrics, recommendations, comparisons and evidence references.

The final decision path is rule-based Python. It does **not** call an LLM to make allocation decisions.

## What is implemented

- CSV request loading and duplicate/count validation for the expected 500 requests.
- Campaign brief loading from Markdown.
- Read-only querying of eight SQLite databases.
- Cutoff-aware selection/classification of primary and secondary reports.
- Ad-specific spend-authority and limit checks.
- Secondary metric evaluation.
- Structured per-case metrics, rationale and evidence references.
- A/B-test comparison summaries where the required records are available.
- Limited, explicitly provisional two-arm reservation projections for qualifying cases.
- Conservative per-case fallback rows if processing a request raises an exception.
- A local structural and budget-arithmetic evaluator.
- Supporting audit/inspection scripts and focused validation scripts.

## What is incomplete or not implemented

- **No successful Orchestrate API execution is verified.** The recorded final output was generated locally with Python. API integration, API usage and token accounting are not demonstrated.
- **No LLM is integrated into the final decision pipeline.** Local Ollama/Qwen experiments were explored during development but were not retained in the submitted decision path.
- **No rollout allocations were produced** in the final 500-case output. The safeguards were conservative, but the result is not a useful budget recommendation for an agency without further work.
- **No creative recommendations were produced.** The `creative_recommendations_json` array is empty for every case.
- **Creative/media interpretation is incomplete.** There is no complete, validated multimodal review of the supplied creative assets.
- **Comparison coverage is partial.** The output contains 106 comparison records; this is not proof that every possible experiment was identified or that every comparison is statistically or commercially sound.
- **Reservation projections are limited.** Ten provisional two-arm projections were recorded. They are historical calculations and do not establish future performance or permission to spend.
- **No production UI, service/API, database deployment, authentication, monitoring, scheduling or human-approval workflow is included.**
- **No comprehensive semantic evaluation of recommendation quality is included.** The local evaluator checks structure and budget arithmetic; it does not establish that decisions are optimal or that all retrieved evidence is correct.

## Current results and limitations

The supplied `output.csv` is the recorded output artifact from the final local run.

| Measure | Recorded result |
|---|---:|
| Requests processed | 500 |
| Output rows | 500 |
| Unique case IDs | 500 |
| Local evaluator | 500 passed, 0 failed |
| Allocation records | 0 |
| Creative recommendations | 0 |
| Comparison records | 106 |
| Provisional reservation projections | 10 |
| Total unallocated budget | USD 70,136 |
| Malformed JSON cells in output | 0 |

**Interpretation:** “500 passed” means the local evaluator's structural and budget checks passed. It does not mean 500 good marketing decisions were made. The output allocated nothing, left all USD 70,136 unallocated, and generated no creative recommendations. Pending and partial-window evidence was not silently treated as confirmed. That conservative behavior avoids unsupported spend, but the system needs better evidence-resolution and decision-support behavior to become commercially useful.

No official leaderboard score, official evaluator acceptance, successful Orchestrate run, API token count, API cost or measured local runtime is claimed here.

## Repository layout

```text
.
├── README.md
├── output.csv
└── code/
    ├── main.py
    ├── data.py
    ├── briefs.py
    ├── evidence.py
    ├── authority.py
    ├── metrics.py
    ├── requirements.txt
    ├── evaluation/
    │   ├── main.py
    │   ├── evaluation.md
    │   └── usage_report.md
    ├── test_*.py
    ├── audit_*.py
    ├── inspect_*.py
    └── TRACE_LIMITATIONS.md
```

## Input data required to run

The challenge dataset is **not included**. Obtain it from the original challenge materials and place it at the repository root:

```text
dataset/
├── marketing_requests.csv
├── campaign_briefs/*.md
├── ads.sqlite
├── case_scopes.sqlite
├── delivery_report.sqlite
├── outcome_reports.sqlite
├── secondary_reports.sqlite
├── ad_limits.sqlite
├── ab_tests.sqlite
└── video_segment_metrics.sqlite
```

Do not rename the files or put `dataset/` inside `code/`. Check the challenge's terms before sharing the dataset separately.

## Run on Windows (PowerShell)

Requirements: Python 3.10 or later. The main pipeline and evaluator use only the Python standard library.

1. Clone or download this repository.
2. Place the original challenge `dataset/` folder beside `code/`.
3. Open PowerShell in the repository root.
4. Run:

   ```powershell
   py --version
   py -3 .\code\main.py
   py -3 .\code\evaluation\main.py
   ```

The pipeline writes `output.csv` in the repository root. The evaluator writes its report to `code/evaluation/evaluation.md`. If the `py` launcher is unavailable, use `python` instead.

## Validation scripts

The `code/test_*.py`, `code/audit_*.py` and `code/inspect_*.py` files are development-time validation and investigation scripts, not a unified pytest suite. Some require the original dataset.

## Architecture notes

- `main.py` coordinates case processing, metric calculations, allocation gates, comparisons and CSV serialization.
- `data.py` attaches the supplied SQLite files to an in-memory SQLite connection and loads request records.
- `briefs.py` reads Markdown campaign briefs.
- `evidence.py` retrieves records and selects report snapshots using cutoff-aware rules.
- `authority.py` interprets effective-dated spend-limit records and determines whether an ad is authorized.
- `metrics.py` evaluates secondary metric thresholds.
- `evaluation/main.py` checks output coverage, JSON array shape, allowed status values and budget arithmetic.

## Roadmap

1. Distinguish pending, unavailable, failed and confirmed evidence in action plans; provide explicit next steps for missing evidence.
2. Add typed evidence objects, source timestamps, cutoff explanations, conflict handling and traceable row-level provenance.
3. Strengthen allocation logic for shared caps, mutually exclusive constraints, pacing and portfolio-level budget constraints.
4. Validate experiment-arm matching, sample size, measurement windows, uncertainty and statistical significance.
5. Complete creative review against campaign briefs.
6. Add an optional grounded LLM layer for summaries and explanations only; deterministic retrieval and authorization must remain authoritative.
7. Add human approval and auditability before any real budget change.
8. Implement and verify the target Orchestrate/API workflow and official evaluator separately from local tests.
9. Add automated tests, structured logging, configuration, CI and deployment basics.

## Reproducibility and provenance

- `output.csv` is a recorded result, not a guarantee of identical output unless the exact original challenge dataset is used.
- The evaluator and usage reports describe the recorded local run.
- `code/TRACE_LIMITATIONS.md` documents missing prompt/trace/API evidence. No missing traces or token figures have been fabricated.
- The challenge dataset is not included, and no ownership of it is claimed.
