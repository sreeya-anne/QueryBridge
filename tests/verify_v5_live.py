"""Run paced live conversation and reviewer probes outside pytest."""
import argparse
from contextlib import closing
from dataclasses import asdict
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from database import DATABASES, format_schema, initialize_database, inspect_schema
from evaluate import GEMINI_MIN_REQUEST_DELAY, equivalent
from llm import LLMClient, ModelError, generate, semantic_review, Generation
from tests.v5_cases import REVIEW_CASES
from validator import QueryEngine, QueryRejected


class PacedGemini(LLMClient):
    def __init__(self):
        super().__init__("Gemini")
        self.finished_at = 0
        self.calls = 0
        self.paused = False

    def complete(self, prompt):
        sleep(max(0, self.finished_at + GEMINI_MIN_REQUEST_DELAY - monotonic()))
        self.calls += 1
        try:
            return super().complete(prompt)
        except ModelError:
            self.paused = True
            raise
        finally:
            self.finished_at = monotonic()


def verify_descending(sql, reference):
    # The supplied university fixture has an equal student count in each department.
    with TemporaryDirectory() as directory:
        path = initialize_database(Path(directory) / "unequal.sqlite3")
        with closing(sqlite3.connect(path)) as connection, connection:
            connection.execute(
                "INSERT INTO students(name, department_id, admission_year, gpa) VALUES ('Sort Check', 5, 2025, 3.0)")
        engine = QueryEngine(path)
        actual = engine.execute(sql)
        counts = [row[1] for row in actual.rows]
        return equivalent(actual, engine.execute(reference), ordered=False) and counts == sorted(counts, reverse=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--conversation-only", action="store_true")
    args = parser.parse_args()
    client = PacedGemini()
    path = initialize_database(DATABASES["Synthetic University"])
    engine, schema = QueryEngine(path), format_schema(inspect_schema(path))
    evidence = dict(provider=client.provider, model=client.model, settings=client.settings,
                    minimum_request_delay_seconds=GEMINI_MIN_REQUEST_DELAY, conversation=[], semantic_review=[])

    def save():
        evidence["requests"] = client.calls
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(evidence, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    turns = []
    grouping = ("SELECT d.name, COUNT(*) FROM students s JOIN departments d ON d.department_id = s.department_id "
                "GROUP BY d.department_id, d.name")
    questions = (
        ("How many students are there?", "SELECT COUNT(*) FROM students"),
        ("Break that down by department.", grouping),
        ("Sort the departments by student count in descending order.", grouping + " ORDER BY COUNT(*) DESC"),
    )
    for question, reference in questions:
        record = generate(client, engine, "V5", question, schema, context=turns)
        result = dict(question=question, reference_sql=reference, trace=asdict(record))
        evidence["conversation"].append(result)
        if record.status == "sql" and record.validation == "valid":
            try:
                actual = engine.execute(record.sql)
            except QueryRejected as exc:
                result["execution_error"] = str(exc)
            else:
                result["result"] = asdict(actual)
                result["matches_reference"] = equivalent(actual, engine.execute(reference), ordered=False)
                if question == questions[-1][0] and result["matches_reference"]:
                    result["sort_verified_on_unequal_counts"] = verify_descending(record.sql, reference)
                turns.append(dict(question=question, sql=record.sql,
                                  summary=f"Returned {len(actual.rows)} rows and {len(actual.columns)} columns."))
        save()
        print("Conversation:", question, result.get("matches_reference", record.status), flush=True)
        if client.paused:
            break

    for name, question, candidate, reference, ordered in (() if args.conversation_only else REVIEW_CASES):
        if client.paused:
            break
        check = engine.validate(candidate)
        assert check.valid and not equivalent(engine.execute(candidate), engine.execute(reference), ordered)
        record = Generation("V5", "", "", status="sql", original_sql=candidate, validation=check.category,
                            original_validation=check.category, provider=client.provider, model=client.model)
        semantic_review(client, engine, record, question, schema, ())
        result = dict(case=name, question=question, reference_sql=reference, ordered=ordered, trace=asdict(record))
        if record.status == "sql" and record.validation == "valid":
            result["matches_reference"] = equivalent(engine.execute(record.sql), engine.execute(reference), ordered)
        evidence["semantic_review"].append(result)
        save()
        print("Review:", name, record.review_verdict, result.get("matches_reference"), flush=True)
    return 1 if client.paused else 0


if __name__ == "__main__":
    raise SystemExit(main())
