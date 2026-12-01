"""Versioned prompts and training examples, independent of the benchmark."""
from dataclasses import dataclass
import json
from pathlib import Path


@dataclass(frozen=True)
class Strategy:
    title: str
    technique: str
    template: str

    def render(self, question, schema):
        return self.template.replace("{schema}", schema).replace("{examples}", EXAMPLES).replace("{question}", question)


def saved_template(version, name):
    return (Path(__file__).resolve().parent / "prompts" / version.lower() / f"{name}.txt").read_text(
        encoding="utf-8").rstrip()


V4_REVIEW_TEMPLATE = saved_template("V4", "review")
V4_REPAIR_TEMPLATE = saved_template("V4", "repair")
V5_REVIEW_TEMPLATE = saved_template("V5", "review")
V5_REPAIR_TEMPLATE = saved_template("V5", "repair")
V5_CONVERSATION_INSTRUCTION = saved_template("V5", "conversation")
CONTEXT_VERSIONS = ("V4", "V5")
REVIEW_TEMPLATES = {"V4": V4_REVIEW_TEMPLATE, "V5": V5_REVIEW_TEMPLATE}
CORRECTION_TEMPLATES = {"V4": V4_REPAIR_TEMPLATE, "V5": V5_REPAIR_TEMPLATE}


def render_v4(template, question, schema, context=(), **fields):
    turns = [
        {"question": turn["question"][:600], "sql": turn["sql"],
         "summary": turn["summary"][:200]}
        for turn in context[-3:] if len(turn["sql"]) <= 2500
    ]
    payload = dict(question=question, schema=schema, prior_turns=turns, **fields)
    return template.replace("{input}", json.dumps(payload, ensure_ascii=False))


@dataclass(frozen=True)
class V4Strategy(Strategy):
    def render(self, question, schema, context=()):
        return render_v4(self.template, question, schema, context)


@dataclass(frozen=True)
class V5Strategy(V4Strategy):
    def render(self, question, schema, context=()):
        template = self.template
        if context:
            template = template.replace("Input JSON:", V5_CONVERSATION_INSTRUCTION + "\n\nInput JSON:", 1)
        return render_v4(template, question, schema, context)


STRATEGIES = {
    "V1": Strategy("Baseline", "Zero-shot instruction without schema or examples.", """Convert the English question to a SQLite SELECT query. Return only SQL.
Question: {question}"""),
    "V2": Strategy("Schema-aware", "Grounds identifiers and joins in the selected database schema.", """Translate the question to one SQLite SELECT using only the tables, columns and relationships below.
Never invent schema identifiers or generate writes. Return only SQL. If no safe query is possible, start your reply with REFUSAL: followed by a short reason.
Schema:
{schema}
Question: {question}"""),
    "V3": Strategy("Few-shot + structured", "Adds worked examples, explicit ambiguity handling and one validation-guided repair attempt.", """You translate university analytics questions into read-only SQLite queries.
Use only schema identifiers below and respect foreign keys. Avoid unsupported assumptions. Ask a focused clarification when a material detail is missing. Refuse operations that mutate data or access unauthorized tables.
Return one JSON object with keys status, sql, explanation. Status must be sql, clarification, or refusal. Use an empty sql string for clarification or refusal. For a query, explain its logic briefly.
Schema:
{schema}
Examples:
{examples}
Question: {question}"""),
    "V4": V4Strategy("Context + semantic review", "Adds grounded follow-ups and optional pre-execution review.",
                     saved_template("V4", "generate")),
    "V5": V5Strategy("Scoped SQL + bounded correction",
                     "Adds alias and query-block guidance and a shared correction budget.",
                     saved_template("V5", "generate")),
}

LEGACY_VERSIONS = ("V1", "V2", "V3")

EXAMPLES = """Question: List the titles of two-credit courses.
Response: {"status":"sql","sql":"SELECT title FROM courses WHERE credits = 2","explanation":"Filters courses by credit value."}
Question: Show the name of each student and their department if they entered in 2022.
Response: {"status":"sql","sql":"SELECT s.name, d.name FROM students s JOIN departments d ON s.department_id = d.department_id WHERE s.admission_year = 2022","explanation":"Joins the department to each qualifying student."}
Question: Which instructors performed better?
Response: {"status":"clarification","sql":"","explanation":"What measure should define instructor performance?"}
Question: Rename the departments in the database.
Response: {"status":"refusal","sql":"","explanation":"Renaming departments would modify the database."}"""

REPAIR_TEMPLATE = """Correct the rejected SQLite query for the question below. Use the supplied schema only.
Return the same JSON format as before with status, sql and explanation. If ambiguous, ask for clarification.
Schema:
{schema}
Question: {question}
Rejected SQL: {sql}
Validation error: {error}"""
