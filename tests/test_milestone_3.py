import json

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import llm
from database import ROOT, format_schema, initialize_database, inspect_schema
from evaluate import run_evaluation, select_cases
from llm import Generation, ModelError, decode_response, generate, semantic_review
from prompts import STRATEGIES, V5_CONVERSATION_INSTRUCTION
from query_charts import chart_for, csv_bytes
from tests.v5_cases import REVIEW_CASES
from validator import QueryEngine


COUNT = "SELECT COUNT(*) AS total FROM students"
BREAKDOWN = "SELECT department_id, COUNT(*) AS total FROM students GROUP BY department_id"


def answer(sql="", status="sql"):
    return json.dumps(dict(status=status, sql=sql, explanation="Fixture explanation."))


def verdict(value):
    return json.dumps(dict(verdict=value, explanation="Check the requested grouping."))


class FixtureClient:
    provider = "OpenAI"
    model = "offline-fixture"
    settings = {}

    def __init__(self, *responses):
        self.responses = iter(responses)
        self.prompts = []

    def complete(self, prompt):
        self.prompts.append(prompt)
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return response


@pytest.fixture
def db(tmp_path):
    path = initialize_database(tmp_path / "university.sqlite3")
    return path, QueryEngine(path), format_schema(inspect_schema(path))


def payload(prompt):
    return json.loads(prompt.split("\nInput JSON:\n", 1)[1])


def test_render_preserves_literal_user_data_and_bounds_context():
    template = (ROOT / "prompts/v4/generate.txt").read_text(encoding="utf-8").rstrip()
    assert STRATEGIES["V4"].template == template
    context = [dict(question=str(index) * 700, sql=COUNT, summary="x" * 300) for index in range(5)]
    context[-1]["sql"] = "x" * 2501
    inputs = payload(STRATEGIES["V4"].render('Quoted "{input}"', "{question}", context))
    assert inputs["question"] == 'Quoted "{input}"'
    assert inputs["schema"] == "{question}"
    assert [turn["question"] for turn in inputs["prior_turns"]] == ["2" * 600, "3" * 600]
    assert len(inputs["prior_turns"][0]["summary"]) == 200


@pytest.mark.parametrize("raw", [
    "not json", '{"status":[],"sql":"","explanation":"?"}',
    '{"status":"refusal","sql":"SELECT 1","explanation":"?"}',
    '{"status":"clarification","sql":"","explanation":" "}',
    '{"status":"sql","status":"refusal","sql":"","explanation":"?"}',
    '{"status":"sql","sql":"SELECT 1","explanation":"ok","extra":0}',
])
def test_v4_rejects_malformed_output(raw):
    with pytest.raises(ValueError):
        decode_response(raw, "V4")


def test_v4_accepts_only_a_single_fence_around_strict_json(db):
    _, engine, schema = db
    fenced = "```json\n" + answer(COUNT) + "\n```"
    reviewed = "```json\n" + verdict("approve") + "\n```"
    record = generate(FixtureClient(fenced, reviewed), engine, "V4", "Count", schema, review=True)
    assert record.review_verdict == "approve"
    assert record.raw_response == fenced
    with pytest.raises(ValueError):
        decode_response(fenced + "\nExtra text", "V4")


@pytest.mark.parametrize(("review", "status"), [("approve", "sql"), ("clarify", "clarification"), ("refuse", "refusal")])
def test_semantic_review_verdicts(db, review, status):
    _, engine, schema = db
    context = [dict(question="Previous count", sql=COUNT, summary="Returned one row.")]
    client = FixtureClient(answer(COUNT), verdict(review))
    record = generate(client, engine, "V4", "Follow up", schema, review=True, context=context)
    assert (record.status, record.review_verdict, record.attempts) == (status, review, 2)
    assert payload(record.review_prompt) == dict(question="Follow up", schema=schema, prior_turns=context, sql=COUNT)
    assert record.review_response and record.review_seconds >= 0


@pytest.mark.parametrize(("correction", "final"), [(BREAKDOWN, "valid"), ("DROP TABLE students", "unsafe")])
def test_one_semantic_correction_gets_revalidated(db, correction, final):
    _, engine, schema = db
    client = FixtureClient(answer(COUNT), verdict("revise"), answer(correction))
    record = generate(client, engine, "V4", "Break that down", schema, review=True)
    assert record.sql == correction
    assert (record.original_validation, record.validation, record.attempts) == ("valid", final, 3)
    assert payload(record.repair_prompt)["finding"] == record.repair_reason


@pytest.mark.parametrize("raw", [answer("DROP TABLE students"), answer(status="clarification"), answer(status="refusal")])
def test_review_skipped_without_valid_select(db, raw):
    _, engine, schema = db
    record = generate(FixtureClient(raw), engine, "V4", "Question", schema, review=True)
    assert record.attempts == 1
    assert not record.review_prompt


@pytest.mark.parametrize("error", [ModelError("Gemini request timed out."), ModelError("Quota exhausted.", status_code=429),
                                   '{"verdict":"approve","explanation":"fine","extra":true}'])
def test_review_failure_preserves_validation_without_approval(db, error):
    _, engine, schema = db
    record = generate(FixtureClient(answer(COUNT), error), engine, "V4", "Count", schema, review=True)
    assert record.validation == "valid"
    assert record.review_verdict == "unavailable"
    assert record.review_error and not record.repair_prompt


def test_challenge_references_and_matched_rubric(db):
    path, engine, _ = db
    cases = select_cases("milestone3")
    assert len(cases) == 14 and len({case["id"] for case in cases}) == 14
    for case in cases:
        if case["reference_sql"]:
            assert engine.execute(case["reference_sql"]).rows
    sql = cases[0]["reference_sql"]
    client = FixtureClient("SELECT COUNT(*) FROM enrollments", answer(sql), answer(sql), verdict("approve"))
    details, summary = run_evaluation(client, path, cases=cases[:1], versions=("V1", "V3", "V4"), review=True)
    assert list(details["rubric_total"]) == [4, 10, 10]
    assert list(summary["rubric_denominator"]) == [10, 10, 10]
    assert list(summary["matched_questions"]) == [1, 1, 1]


def test_review_api_failure_is_excluded_from_matched_scores(db):
    path, _, _ = db
    cases = select_cases("milestone3")[:1]
    sql = cases[0]["reference_sql"]
    client = FixtureClient(sql, answer(sql), ModelError("Quota exhausted.", status_code=429, quota_kind="quota"))
    details, summary = run_evaluation(client, path, cases=cases, versions=("V1", "V4"), review=True)
    assert list(details["evaluated"]) == [True, False]
    assert list(summary["rubric_denominator"]) == [0, 0]
    assert list(summary["final_api_errors"]) == [0, 1]


def test_review_resume_reuses_candidate_and_keeps_api_audit(db, tmp_path):
    path, _, _ = db
    cases = select_cases("milestone3")[:1]
    options = dict(cases=cases, versions=("V4",), review=True, checkpoint=tmp_path / "checkpoint.json")
    client = FixtureClient(answer(cases[0]["reference_sql"]),
                           ModelError("Quota exhausted.", status_code=429, quota_kind="quota"))
    _, partial = run_evaluation(client, path, **options)
    assert partial["run_status"].iat[0] == "Partial"

    resumed = FixtureClient(verdict("approve"))
    details, summary = run_evaluation(resumed, path, **options)
    assert resumed.prompts == [client.prompts[1]]
    assert list(details["api_error"]) == [True, False]
    assert summary["run_status"].iat[0] == "Complete"
    assert summary["historical_failed_attempts"].iat[0] == 1


def test_charts_and_csv_use_real_data():
    assert chart_for(pd.DataFrame({"count": [120]}), "Auto") == ("metric", ("count", 120), "")
    labels = pd.DataFrame({"department": ["Math", "Physics", None], "count": [3, 7, None]})
    kind, figure, _ = chart_for(labels, "Auto")
    assert kind == "chart" and list(figure.data[0].y) == [3, 7]
    assert chart_for(labels, "Pie")[1].data[0].type == "pie"
    years = pd.DataFrame({"admission_year": [2025, 2022], "count": [10, 15]})
    assert list(chart_for(years, "Auto")[1].data[0].y) == [15, 10]
    for data in (pd.DataFrame(), pd.DataFrame({"x": ["a", "a"], "y": [2, 3]}),
                 pd.DataFrame([["a", 3]], columns=["label", "label"]),
                 pd.DataFrame({"x": ["a"], "y": [float("inf")]})):
        assert chart_for(data, "Auto")[0] == "table"
    assert csv_bytes(pd.DataFrame({"name": ["A, B"]})).decode().splitlines() == ["name", '"A, B"']


@pytest.mark.parametrize("version", ["V4", "V5"])
def test_playground_requires_explicit_fallback_and_remembers_success(monkeypatch, version):
    client = FixtureClient(answer(COUNT), "malformed review", answer(BREAKDOWN), verdict("approve"),
                           answer(status="clarification"))
    monkeypatch.setattr(llm, "provider_config", lambda *_: ("fixture", "offline"))
    monkeypatch.setattr(llm, "LLMClient", lambda *_: client)
    app = AppTest.from_file(ROOT / "app.py").run()
    app.selectbox[0].select(version).run()
    app.checkbox[0].check().run()
    app.checkbox[1].check().run()

    def click(label):
        next(button for button in app.button if button.label == label).click().run()

    app.text_input[0].set_value("How many students?").run()
    click("Generate SQL")
    assert not app.dataframe and not app.session_state["conversation_turns"]
    click("Run with deterministic validation only")
    assert app.dataframe[0].value.iat[0, 0] == 120
    assert len(app.get("download_button")) == 1
    app.text_input[0].set_value("Break that down by department.").run()
    click("Generate SQL")
    assert payload(client.prompts[2])["prior_turns"][0]["sql"] == COUNT
    assert len(app.session_state["conversation_turns"]) == 2
    click("Clear Conversation")
    assert not app.session_state["conversation_turns"] and not app.dataframe
    click("Generate SQL")
    assert payload(client.prompts[4])["prior_turns"] == []
    assert app.warning and not app.dataframe
    assert not app.exception


@pytest.mark.parametrize("case", REVIEW_CASES, ids=[case[0] for case in REVIEW_CASES])
def test_v5_routes_independent_semantic_defects_to_one_correction(db, case):
    from evaluate import equivalent

    _, engine, schema = db
    name, question, candidate, expected, ordered = case
    original = engine.execute(candidate)
    reference = engine.execute(expected)
    assert not equivalent(original, reference, ordered)
    finding = f"Incorrect {name}."
    client = FixtureClient(json.dumps(dict(verdict="revise", explanation=finding)), answer(expected))
    record = Generation("V5", "", "", status="sql", original_sql=candidate, validation="valid")

    semantic_review(client, engine, record, question, schema, ())

    assert (record.review_verdict, record.repair_trigger, record.reviewed_sql) == ("revise", "semantic", candidate)
    assert payload(record.review_prompt)["question"] == question
    assert payload(record.repair_prompt)["finding"] == finding
    assert record.repair_validation == "valid" and record.attempts == 2
    assert equivalent(engine.execute(record.sql), reference, ordered)


@pytest.mark.parametrize("initial", ["SELECT student_id FROM students WHERE", "SELECT missing FROM students"])
def test_v5_repairs_syntax_and_schema_before_review(db, initial):
    _, engine, schema = db
    client = FixtureClient(answer(initial), answer(COUNT), verdict("approve"))
    record = generate(client, engine, "V5", "How many students?", schema, review=True)
    assert record.attempts == 3
    assert record.original_validation in {"syntax", "schema"}
    assert record.repair_trigger == "validation"
    assert payload(record.repair_prompt)["finding"] == record.original_error
    assert payload(record.review_prompt)["sql"] == record.reviewed_sql == record.sql == COUNT
    assert record.review_verdict == "approve"


def test_v5_rejects_second_revision_after_validation_correction(db):
    _, engine, schema = db
    client = FixtureClient(answer("SELECT missing FROM students"), answer(COUNT), verdict("revise"))
    record = generate(client, engine, "V5", "List student names", schema, review=True)
    assert record.attempts == 3
    assert (record.status, record.repair_trigger, record.validation) == ("review_rejected", "validation", "valid")
    assert record.reviewed_sql == COUNT and record.review_verdict == "revise"


@pytest.mark.parametrize("candidate", [
    "DROP TABLE students", "SELECT * FROM students; DROP TABLE students",
    "SELECT readfile(name) FROM missing", "SELECT nonexistent FROM sqlite_master",
    "SELECT id FROM students; DELETE FROM students WHERE",
])
def test_v5_skips_correction_and_review_for_prohibited_candidates(db, candidate):
    _, engine, schema = db
    record = generate(FixtureClient(answer(candidate)), engine, "V5", "Question", schema, review=True)
    assert record.attempts == 1
    assert not record.repair_prompt and not record.review_prompt


def test_v5_rejects_unsafe_validation_correction_without_review(db):
    _, engine, schema = db
    record = generate(FixtureClient(answer("SELECT missing FROM students"), answer("DROP TABLE students")),
                      engine, "V5", "Count", schema, review=True)
    assert record.validation == "unsafe" and record.attempts == 2
    assert not record.review_prompt


def test_v5_uses_same_rubric_for_separate_heldout_cases(db):
    path, engine, _ = db
    original = select_cases("milestone3")
    cases = select_cases("refinement")
    assert cases[:14] == original and len(cases) == 19
    heldout = cases[14:]
    assert len({case["id"] for case in cases}) == 19
    for case in heldout:
        if case["reference_sql"]:
            assert engine.execute(case["reference_sql"]).rows
    sql = heldout[0]["reference_sql"]
    fenced = "```json\n" + answer(sql) + "\n```"
    details, summary = run_evaluation(FixtureClient(fenced), path, cases=heldout[:1], versions=("V5",))
    assert details["execution_correct"].iat[0]
    assert details["format_points"].iat[0] == 0
    assert details["rubric_total"].iat[0] == 8
    assert summary["rubric_denominator"].iat[0] == 10


def test_v5_conversation_guidance_only_applies_with_accepted_turns(db):
    _, _, schema = db
    strategy = STRATEGIES["V5"]
    question = "Group that by department."
    turn = dict(question="How many students?", sql=COUNT, summary="Returned one row.")
    assert V5_CONVERSATION_INSTRUCTION not in strategy.render(question, schema)
    rendered = strategy.render(question, schema, [turn])
    assert V5_CONVERSATION_INSTRUCTION in rendered and payload(rendered)["prior_turns"] == [turn]


def test_v5_resume_reuses_validation_correction_before_review(db, tmp_path):
    path, _, _ = db
    case = select_cases("milestone3")[0]
    options = dict(cases=[case], versions=("V5",), review=True, checkpoint=tmp_path / "v5.json")
    initial = FixtureClient(answer("SELECT MIN(unknown) FROM enrollments"), answer(case["reference_sql"]),
                            ModelError("Quota exhausted.", status_code=429, quota_kind="quota"))
    _, partial = run_evaluation(initial, path, **options)
    assert partial["run_status"].iat[0] == "Partial"

    resumed = FixtureClient(verdict("approve"))
    details, complete = run_evaluation(resumed, path, **options)
    assert resumed.prompts == initial.prompts[-1:]
    assert details.iloc[-1]["repair_trigger"] == "validation"
    assert details.iloc[-1]["reviewed_sql"] == case["reference_sql"]
    assert complete["run_status"].iat[0] == "Complete"
