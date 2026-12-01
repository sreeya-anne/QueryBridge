# QueryBridge

**An Intelligent Natural Language to SQL Assistant**  
**University Prompt Engineering project · Team query.exe · Problem C8**

QueryBridge studies how prompt design affects the translation of English questions into SQLite queries. The playground exposes each model response and its validation result. The lab compares matched prompts, and the evaluation runner measures their behavior against a held-out benchmark.

## Setup

Python 3.11 or newer is required. From the project directory in Windows PowerShell, run:

    python -m venv .venv
    .\.venv\Scripts\python.exe -m pip install -r requirements.txt
    Copy-Item .env.example .env
    .\.venv\Scripts\python.exe database.py

On macOS or Linux use .venv/bin/python and cp in the corresponding commands. Database initialization also runs automatically on first app launch.

In `.env`, set `OPENAI_API_KEY` for the default provider and optionally set `OPENAI_MODEL`. To use Gemini, set `GOOGLE_API_KEY` and optionally `GEMINI_MODEL`. Use a model that supports text output in the selected API. The database explorer, prompt previews, and benchmark browser work without credentials. Live calls require network access, provider quota, and a valid key. The legacy full evaluation makes 102 initial requests plus any V3 correction requests.

## Run the app

    .\.venv\Scripts\python.exe -m streamlit run app.py

Open the local URL printed by Streamlit. Use the sidebar to select the database, provider, and page.

V5 with review is the recommended strategy for the tested Gemini configuration. V3 is the lower-request option and matched V5's SQL accuracy on the benchmark fixture. [Matched comparison and limitations](docs/milestone-3/comparison.md)

- **Query Playground** generates, validates, explains, and executes a query. Choose V4 or V5 to enable follow-ups or semantic review. Use **Clear Conversation** to start over. Results support CSV download and Table, Auto, Bar, Line and Pie views.
- **Database Explorer** shows columns, foreign keys, and samples.
- **Prompt Engineering Lab** previews all five strategies and compares selected live outputs, including the exact generation, reviewer and correction inputs when used.
- **Evaluation Dashboard** compares selected versions on the historical benchmark, the 14-question Milestone 3 challenge set, or the V5 comparison with five additional held-out questions.
- **About Project** describes the problem and workflow.

## Run an experiment or the tests

    .\.venv\Scripts\python.exe evaluate.py
    .\.venv\Scripts\python.exe evaluate.py --limit 1 --out results/smoke
    .\.venv\Scripts\python.exe evaluate.py --provider Gemini
    .\.venv\Scripts\python.exe evaluate.py --provider Gemini --size milestone3 --versions V1 V3 V4 --review
    .\.venv\Scripts\python.exe evaluate.py --provider Gemini --size refinement --versions V1 V3 V4 V5 --review
    .\.venv\Scripts\python.exe -m pytest -q

The first command runs the historical benchmark with OpenAI. The second exercises V1, V2 and V3 on one question. The third runs the historical benchmark with Gemini. With the three legacy versions selected, Quick runs 12 fixed questions (36 initial requests) and Full runs 34 questions (102 initial requests). On the CLI, use `--size quick` to select the same quick set. V3 may make additional requests for repair.

The Milestone 3 command plans 42 generation requests across V1, V3 and V4, plus V3 corrections and optional V4 review and correction. Omit `--review` to compare generation without V4 review. To resume a Milestone 3 run, add `--resume <checkpoint-path>` to the original command with the same provider, case set, versions and review option. See the [Milestone 3 comparison](docs/milestone-3/comparison.md) for the 10-point rubric and live results.

The V5 comparison plans 76 generation requests across four versions, plus eligible corrections and optional V4/V5 review. It reports both the original challenge set and the additional held-out cases in the comparison report. V5 uses at most three requests per question.

The repository includes the completed V5 comparison for offline viewing. In **Evaluation Dashboard**, select **Synthetic University**, **Gemini** with model `gemini-3.5-flash-lite`, **V5 comparison (challenge and held-out)**, versions **V1, V3, V4, V5**, and enable semantic review. **View latest saved evaluation** loads the bundled checkpoint and uses its matching CSV export names. Viewing this run requires no provider key.

Each attempted run writes `results/evaluation_results_<UTC timestamp>.csv`, `results/evaluation_summary_<UTC timestamp>.csv`, and two timestamped HTML charts by default. The detail CSV preserves API errors and timings. The summary reports evaluated cases and API failures separately. Use `--out` to select another directory.

### Resume a partial evaluation

In the Evaluation Dashboard, select the same database, provider, model and evaluation size. Choose the saved checkpoint under **Resume a partial run**, then click **Resume evaluation**. An interrupted run from before checkpoints were added can be selected by its results CSV filename. Successful evaluations, including scored failures, are reused. If a V3 repair request failed, the original response is reused and only the repair request is sent again.

Wait until the provider's retry time has passed. For a daily quota, verify that quota is available again before resuming. Gemini evaluation calls run sequentially with at least five seconds between the end of one request and the start of the next, including V3 repair requests. You can set a longer delay. Automatic retries are off by default. Opting in allows up to two additional requests for confirmed temporary rate limits, and each may incur charges. Daily and unclassified HTTP 429 errors always pause. A provider Retry-After is enforced on resume, even for an HTTP error other than 429.

For a checkpoint, use the same arguments that selected the original question set:

    .\.venv\Scripts\python.exe evaluate.py --provider Gemini --size quick --resume results/evaluation_checkpoint_<timestamp>.json

To continue the pre-checkpoint Quick run, use its detail CSV:

    .\.venv\Scripts\python.exe evaluate.py --provider Gemini --size quick --resume-csv results/evaluation_results_20261121T085055_919105Z.csv

The evaluator checkpoints responses before scoring and saves each case result as it finishes. The Partial/Complete CSV snapshots remain separate. Comparison metrics use only questions evaluated by every selected prompt version. Per-version API request and evaluation counts include the rest of the run history.

## Prompt strategies

The [Milestone 2 evidence checklist](docs/milestone-2-checklist.md) links the versioned prompt artifacts, controlled test evidence, and remaining live checks.

| Version | Intervention | Question under study |
| --- | --- | --- |
| V1 | Minimal zero-shot instruction | How well does the model infer a plausible query without schema context? |
| V2 | Actual table names, typed columns, foreign keys, and output restrictions | Does grounding improve valid SQL and schema use? |
| V3 | V2-style grounding, separate worked examples, JSON response, ambiguity handling, and one validation-guided correction for eligible errors | How does a structured generation and correction pipeline affect accuracy and latency? |
| V4 | Schema and question as structured data, bounded conversation context, and optional semantic review and one correction | Can review catch valid SQL that answers the wrong question? |
| V5 | Explicit column scope, raw JSON instructions, follow-up guidance and one shared correction budget | Can the pipeline improve format and accuracy on both challenge and held-out questions? |

The V3 detail export includes original and corrected SQL, prompts, raw responses, and validation outcomes. The summary describes final pipeline behavior. Compare initial validation columns to isolate changes before repair.

## Data and validation

The deterministic SQLite fixture contains 120 synthetic students, 5 departments, 20 courses, 10 instructors, and 360 enrollments. Departments connect to students, instructors, and courses. Courses reference instructors, and enrollments link students to courses with term and score. The separate JSON benchmark contains 34 questions, including 26 executable reference queries, 3 clarification cases, and 5 unsafe requests.

SQLGlot screens for a single SELECT. SQLite prepares it under an authorizer that restricts reads to known tables, then executes it through a read-only connection. A progress handler limits execution to approximately two seconds. The query engine also caps each result at 5,000 rows and approximately 8 MB.

V4 and V5 review is off by default. When enabled, it runs only on validated SQL. V5 can spend its correction on an eligible syntax or schema error before review or on a semantic mismatch after review. Every correction goes through deterministic validation. Approval applies to the exact query reviewed. When the reviewer requests a further revision after V5 has used its correction, the pipeline stops. If review fails, the Playground offers an explicit deterministic-validation-only option. The [V4 and V5 templates](docs/milestone-3/prompts.md) show the inputs and execution order.

## Deployment

For Streamlit Community Cloud, select this repository, the branch you intend to publish, and `app.py` as the entry point. The host installs `requirements.txt` and the app initializes the synthetic SQLite database on first use. Configure provider keys and optional model names as top-level secrets in the app settings. For a self-hosted Streamlit process, supply the same names as environment variables or through a local `.env`. Use a writable app data directory and keep evaluation checkpoints on persistent storage if you need to resume after a restart.

[Streamlit deployment guide](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy) · [Community Cloud secrets](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management)

The submission was tested with Python 3.13 and Streamlit 1.67. Select Python 3.13 in Community Cloud to match the tested runtime.

## Metrics and limitations

See [experiment methodology](docs/experiment-methodology.md) for denominators, comparison rules, and evidence fields. The project uses Streamlit, SQLite, OpenAI Responses API, optional Gemini, Pandas, SQLGlot, Plotly, python-dotenv, and pytest.

The included benchmark covers one small synthetic schema. Result equivalence on that fixture can accept different SQL that happens to return the same rows. V3 combines several interventions, so the experiment cannot attribute a gain to any one technique. Provider defaults may produce variations across repeated runs. The database selector lists the supplied synthetic database. Spider import is outside this implementation.
