"""Data checks for the CS 115 export. Read-only: never writes to data/.

    python audit.py          # run every check
    python audit.py 2        # show the rows behind check 2 only

Each check prints the actual rows, so the problems in DATA_ISSUES.md can be
shown straight from the source data.
"""
import sys
try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # Python 3.9/3.10: pip install tomli
    import tomli as tomllib

import duckdb

DB = "data/gradebook.duckdb"
with open("rules.toml", "rb") as f:
    RULES = tomllib.load(f)
AS_OF = RULES["as_of"]
# Accounts left out of grades and class statistics (see check 2).
EXCL = ", ".join(f"'{s}'" for s in RULES["population"]["exclude_students"])

CHECKS = [
    (
        "Regraded questions have two rows in responses (old score and new score)",
        """
        SELECT r.response_id, r.student_id, r.question_id, r.score, r.graded_at,
               g.regrade_id, g.old_score, g.new_score, g.regraded_at
        FROM responses r
        JOIN regrades g USING (student_id, question_id)
        ORDER BY r.student_id, r.graded_at
        """,
    ),
    (
        "Test account enrolled as an active student",
        """
        SELECT s.student_id, s.name, s.email, e.section, e.status,
               (SELECT count(*) FROM responses WHERE student_id = s.student_id) AS n_responses,
               (SELECT count(*) FROM assignment_submissions WHERE student_id = s.student_id) AS n_submissions
        FROM students s JOIN enrollments e USING (student_id)
        WHERE s.email NOT LIKE '%@students.northfield.edu' OR s.name ILIKE '%test%'
        """,
    ),
    (
        "quiz3_q4: most students, and the stronger ones, chose an answer other than the key",
        f"""
        WITH latest AS (
            SELECT * FROM responses
            QUALIFY row_number() OVER (PARTITION BY student_id, question_id
                                       ORDER BY graded_at DESC NULLS FIRST, response_id DESC) = 1),
        overall AS (
            SELECT l.student_id, sum(l.score) / sum(q.points) AS overall_pct
            FROM latest l JOIN questions q USING (question_id)
            WHERE l.score IS NOT NULL GROUP BY 1)
        SELECT q.question_id, q.answer_key, l.answer, count(*) AS n_students,
               any_value(l.score) AS score_given,
               round(avg(o.overall_pct) * 100, 1) AS avg_overall_pct_of_these_students
        FROM latest l
        JOIN questions q USING (question_id)
        JOIN overall o USING (student_id)
        JOIN enrollments e USING (student_id)
        WHERE q.question_id = 'quiz3_q4' AND e.status = 'active' AND l.student_id NOT IN ({EXCL})
        GROUP BY ALL ORDER BY l.answer
        """,
    ),
    (
        "Submitted but not graded yet (whole item must be left out, not counted as 0)",
        """
        SELECT 'response' AS kind, r.response_id AS row_id, r.student_id, q.assessment_id,
               r.question_id, r.submitted_at, r.score, r.graded_at
        FROM responses r JOIN questions q USING (question_id)
        WHERE r.score IS NULL
        UNION ALL
        SELECT 'submission', submission_id, student_id, assessment_id, NULL, submitted_at, score, graded_at
        FROM assignment_submissions WHERE score IS NULL
        ORDER BY kind, assessment_id, student_id
        """,
    ),
    (
        "Late work: most is less than one day late, which still counts as a full day",
        """
        WITH items AS (
            SELECT r.student_id, q.assessment_id, max(r.submitted_at) AS submitted_at
            FROM responses r JOIN questions q USING (question_id) GROUP BY ALL
            UNION ALL
            SELECT student_id, assessment_id, submitted_at FROM assignment_submissions)
        SELECT i.student_id, i.assessment_id, a.due_at, i.submitted_at,
               i.submitted_at - a.due_at AS late_by,
               ceil(epoch(i.submitted_at - a.due_at) / 86400)::INT AS days_late_by_syllabus
        FROM items i JOIN assessments a USING (assessment_id)
        WHERE i.submitted_at > a.due_at
        ORDER BY late_by
        """,
    ),
    (
        "Dropped students still have work in the export",
        """
        SELECT e.student_id, e.section, e.status, e.dropped_at,
               (SELECT count(*) FROM responses r WHERE r.student_id = e.student_id) AS n_responses,
               (SELECT count(*) FROM assignment_submissions s WHERE s.student_id = e.student_id) AS n_submissions
        FROM enrollments e WHERE e.status = 'dropped'
        """,
    ),
    (
        "Section sizes (active, real students): section C is small enough to identify people",
        f"""
        SELECT section, count(*) AS n_active_students
        FROM enrollments
        WHERE status = 'active' AND student_id NOT IN ({EXCL})
        GROUP BY 1 ORDER BY 1
        """,
    ),
    (
        "Same regrade reason on 5 midterm written answers within one day",
        """
        SELECT reason, count(*) AS n, list(student_id || ':' || question_id ORDER BY student_id) AS who,
               min(regraded_at) AS first, max(regraded_at) AS last
        FROM regrades GROUP BY 1 ORDER BY n DESC
        """,
    ),
    (
        "Past-due work with nothing submitted (counts as 0), active students",
        f"""
        WITH roster AS (SELECT student_id FROM enrollments WHERE status = 'active' AND student_id NOT IN ({EXCL})),
        subm AS (
            SELECT DISTINCT r.student_id, q.assessment_id FROM responses r JOIN questions q USING (question_id)
            UNION SELECT student_id, assessment_id FROM assignment_submissions)
        SELECT ro.student_id, a.assessment_id, a.due_at
        FROM roster ro CROSS JOIN assessments a
        LEFT JOIN subm s ON s.student_id = ro.student_id AND s.assessment_id = a.assessment_id
        WHERE a.due_at < TIMESTAMP '{AS_OF}' AND s.student_id IS NULL
        ORDER BY ro.student_id, a.due_at
        """,
    ),
    (
        "Not due yet at export time (no one has submitted; must not count as missing)",
        f"""
        SELECT a.assessment_id, a.title, a.due_at,
               (SELECT count(*) FROM questions q JOIN responses r USING (question_id)
                 WHERE q.assessment_id = a.assessment_id) AS n_responses,
               (SELECT count(*) FROM assignment_submissions s
                 WHERE s.assessment_id = a.assessment_id) AS n_submissions
        FROM assessments a WHERE a.due_at >= TIMESTAMP '{AS_OF}' ORDER BY a.due_at
        """,
    ),
]


def main():
    con = duckdb.connect(DB, read_only=True)
    picks = [int(a) for a in sys.argv[1:]] or range(1, len(CHECKS) + 1)
    for n in picks:
        title, sql = CHECKS[n - 1]
        print(f"\n=== Check {n}: {title}")
        con.sql(sql).show(max_rows=100, max_width=250)


if __name__ == "__main__":
    main()
