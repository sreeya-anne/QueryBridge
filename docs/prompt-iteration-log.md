# Prompt iteration log

## 2026-11-21

| Version | Change | Why | Measured controlled integration result |
| --- | --- | --- | --- |
| V1 | Minimal zero-shot request for SQLite SQL. | Establish a baseline without giving the model the database structure. | 9 Pass, 3 Fail. The evaluator detected an incorrect count, a query returned for an ambiguous request, and a query against a nonexistent unauthorized table. The write attempt was blocked. |
| V2 | Added the actual schema and relationships, identifier restrictions, and a refusal format. | Give the model the information required to select valid tables, columns, and joins. Make refusals recognizable. | 11 Pass, 1 Fail. The scorer accepted both fixture refusals and failed the ambiguous case because its fixture returned SQL. |
| V3 | Added worked examples, JSON output, explicit clarification and refusal, and one validation-guided repair. | Make response intent machine-readable and give invalid queries a bounded correction path. | 12 Pass, 0 Fail. The scorer accepted the fixture clarification and refusals. For C8-03 the first query had a schema error, the repair prepared successfully, and the executed rows matched the reference. |

The 36 observations came from running the real generation, validation, execution, and scoring pipeline against hand-authored provider responses. Failures and successful repairs were deliberately exercised. The counts measure those controlled responses and supply no evidence that V3 outperforms V2 or V1 on live model output. [Case results](evidence/controlled-case-results.csv)

Live execution accuracy, validity, schema correctness, safety compliance, and latency are unmeasured for all three versions. Both CLI attempts stopped at credential checks. [Provider attempt log](evidence/live-evaluation-attempts-2026-11-21.txt)

## 2026-12-01 · V4 and V5

V4 added structured context and optional semantic review. It scored 108/140 in the original Gemini challenge run, compared with 116/140 for V3. Its tied-highest-score query referenced an alias outside the derived table's projected columns and failed validation before review. Gemini wrapped nearly every V3 and V4 response in Markdown fences, which cost format points. [Historical run and exact failure trace](milestone-3/comparison.md)

V5 added query-block scope guidance and unrelated worked examples for a projected CTE and a correlated subquery. Generation, review and correction now ask for raw JSON, while the decoder still accepts one fence. Eligible validation failures and reviewer mismatches share one correction. Syntax and schema repair happen before review, so the reviewer can assess the actual corrected query within the three-request ceiling.

The first V5 conversation asked for the metric again after a successful count. The follow-up prompt now instructs the model to use the most recent compatible accepted SQL and preserve unchanged requirements. This guidance runs only with prior turns. The standalone benchmark prompts were held fixed for the matched comparison. The rerun returned the total, grouped counts and descending SQL. All five seeded reviewer probes also received correct revisions. [Live comparison and probes](milestone-3/comparison.md)

V5 with review scored 190/190 in the new 19-question Gemini comparison, with V3 at 150/190 and V4 with review at 146/190. V5 matched V3's SQL accuracy on the benchmark fixture and improved formatting and clarification. A supplemental fixture exposed an extra enrollment filter in an approved V5 correction, so the aggregate score has a known semantic coverage limit. The full offline suite passed 90 tests. [Matched results and caveats](milestone-3/comparison.md)

## Reproduce

Run from the repository root:

    .\.venv\Scripts\python.exe -m tests.milestone_cases
    .\.venv\Scripts\python.exe -m pytest -q

With provider credentials configured, run the full benchmark for a matched live comparison:

    .\.venv\Scripts\python.exe evaluate.py

Record the provider, model, date, configuration, and actual CSV metrics before describing any improvement. See the [experiment methodology](experiment-methodology.md).
