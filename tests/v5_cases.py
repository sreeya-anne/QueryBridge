"""Independent, deliberately valid candidates with known semantic defects."""

BASE = "SELECT score, enrollment_id FROM enrollments"
REVIEW_CASES = (
    ("direction", "Return score and enrollment ID for enrollments in increasing score order, then increasing enrollment ID.",
     f"{BASE} ORDER BY score DESC, enrollment_id", f"{BASE} ORDER BY score ASC, enrollment_id", True),
    ("aggregation", "Return the sum of all enrollment scores.",
     "SELECT AVG(score) FROM enrollments", "SELECT SUM(score) FROM enrollments", False),
    ("filter", "Return enrollment IDs for scores strictly above 90.",
     "SELECT enrollment_id FROM enrollments", "SELECT enrollment_id FROM enrollments WHERE score > 90", False),
    ("join", "List each course title and its department name.",
     "SELECT c.title, d.name FROM courses c JOIN departments d ON c.instructor_id = d.department_id",
     "SELECT c.title, d.name FROM courses c JOIN departments d ON c.department_id = d.department_id", False),
    ("limit", "List the first two instructors by ascending instructor ID. Return IDs only.",
     "SELECT instructor_id FROM instructors ORDER BY instructor_id LIMIT 4",
     "SELECT instructor_id FROM instructors ORDER BY instructor_id LIMIT 2", True),
)
