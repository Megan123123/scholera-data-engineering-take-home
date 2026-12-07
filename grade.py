"""Current grade for every CS 115 student, following data/syllabus.md.

    python grade.py
        writes grades.csv (one row per student) and output/item_scores.csv
        (one row per student per quiz, assignment and midterm)

    python grade.py --set late.penalty_per_day=0.05 --out /tmp/whatif.csv --compare grades.csv
        changes one rule from rules.toml for this run only, writes the result
        somewhere else, and lists every student whose grade moved

The pipeline is one SQL step per syllabus rule, in the syllabus's order.
Every rule value comes from rules.toml. data/ is opened read-only.
"""
import argparse
import csv
import os
try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # Python 3.9/3.10: pip install tomli
    import tomli as tomllib

import duckdb

DB = "data/gradebook.duckdb"
CATEGORIES = ("quiz", "assignment", "midterm")


# ---------------------------------------------------------------- settings
def load_rules(path, overrides):
    with open(path, "rb") as f:
        rules = tomllib.load(f)
    for item in overrides:
        key, _, raw = item.partition("=")
        try:
            value = tomllib.loads(f"v = {raw}")["v"]
        except tomllib.TOMLDecodeError:
            value = raw  # bare string, e.g. --set as_of=2026-11-27 12:00:00
        node = rules
        *parents, leaf = key.strip().split(".")
        for p in parents:
            node = node[p]
        if leaf not in node:
            raise SystemExit(f"Unknown rule '{key}'. See rules.toml for the names.")
        node[leaf] = value
    return rules


def sql_list(values):
    # An empty list must not become NOT IN (NULL): that is never true and
    # would silently leave the roster empty.
    return ", ".join("'" + str(v).replace("'", "''") + "'" for v in values) or "''"


# ---------------------------------------------------------------- pipeline
def build(rules):
    """Run every step. Returns an in-memory DuckDB connection holding the results."""
    con = duckdb.connect()
    con.execute(f"ATTACH '{DB}' AS src (READ_ONLY)")

    as_of = f"TIMESTAMP '{rules['as_of']}'"
    late, drop, w = rules["late"], rules["drop"], rules["weights"]
    excluded = sql_list(rules["population"]["exclude_students"])
    day_rounding = "ceil" if late["partial_day_counts_as_full"] else "floor"
    after_penalty = "raw_points - late_penalty_points"
    floor_sql = f"greatest({after_penalty}, 0)" if late["floor_at_zero"] else after_penalty
    counts_missing = "true" if rules["missing"]["counts_as_zero"] else "false"

    # Who gets a grade: active enrollment, not a listed test account.
    con.execute(f"""
        CREATE TABLE roster AS
        SELECT student_id, section FROM src.enrollments
        WHERE status = 'active' AND student_id NOT IN ({excluded})
    """)

    # What-if only: rescore multiple-choice questions against a different key
    # ("B|C" accepts either answer).
    # Empty by default, so the recorded scores are used.
    overrides = rules.get("what_if", {}).get("answer_key_overrides", {})
    rows = ", ".join(f"('{q}', '{k}')" for q, k in overrides.items()) or "(NULL, NULL)"
    con.execute(f"CREATE TABLE key_overrides AS SELECT * FROM (VALUES {rows}) t(question_id, new_key)")

    # Rule 1a. One row per student per question: the most recent graded score.
    # A regrade adds a second row to responses; summing both would double count.
    # Anything submitted or graded after the export time is ignored.
    con.execute(f"""
        CREATE TABLE latest_responses AS
        SELECT r.response_id, r.student_id, r.question_id, q.number, q.assessment_id, q.topic,
               q.points, r.answer, r.submitted_at, r.graded_at,
               CASE WHEN r.graded_at > {as_of} OR r.score IS NULL THEN NULL
                    WHEN k.new_key IS NOT NULL THEN CASE WHEN list_contains(string_split(k.new_key, '|'), r.answer) THEN q.points ELSE 0 END
                    ELSE r.score END AS score
        FROM src.responses r
        JOIN src.questions q USING (question_id)
        JOIN roster USING (student_id)
        LEFT JOIN key_overrides k
               ON k.question_id = r.question_id AND q.kind = 'multiple_choice'
        WHERE r.submitted_at <= {as_of}
        QUALIFY row_number() OVER (
            PARTITION BY r.student_id, r.question_id
            ORDER BY (r.score IS NOT NULL AND r.graded_at <= {as_of}) DESC,
                     r.graded_at DESC, r.response_id DESC) = 1
    """)

    # Rule 1b. Item score = sum of its question scores (quizzes, midterm), or the
    # submission score (assignments). An item is graded only if every part is.
    con.execute(f"""
        CREATE TABLE submitted_items AS
        SELECT l.student_id, l.assessment_id,
               max(l.submitted_at)                         AS submitted_at,
               count(l.score) = count(*)                   AS fully_graded,
               sum(l.score)                                AS raw_points,
               string_agg(l.response_id, ' ' ORDER BY l.number) AS source_rows,
               string_agg(g.regrade_id, ' ' ORDER BY g.regrade_id)   AS regrade_ids
        FROM latest_responses l
        LEFT JOIN src.regrades g
               ON g.student_id = l.student_id AND g.question_id = l.question_id
              AND g.regraded_at <= {as_of}
        GROUP BY l.student_id, l.assessment_id
        UNION ALL
        SELECT s.student_id, s.assessment_id, s.submitted_at,
               s.score IS NOT NULL AND s.graded_at <= {as_of},
               CASE WHEN s.graded_at <= {as_of} THEN s.score END,
               s.submission_id, NULL
        FROM src.assignment_submissions s
        JOIN roster USING (student_id)
        WHERE s.submitted_at <= {as_of}
        QUALIFY row_number() OVER (PARTITION BY s.student_id, s.assessment_id
                                   ORDER BY s.submitted_at DESC, s.submission_id DESC) = 1
    """)

    # Rules 2-4. Every student x every assessment gets exactly one status:
    #   graded          submitted and fully graded: counts, after the late penalty
    #   missing         due date passed, nothing submitted: counts as 0
    #   not_graded_yet  submitted, some part ungraded: left out
    #   not_due_yet     not submitted, not due: left out
    con.execute(f"""
        CREATE TABLE items AS
        WITH base AS (
            SELECT ro.student_id, ro.section, a.assessment_id, a.category, a.due_at,
                   a.points_possible, s.submitted_at, s.raw_points, s.source_rows, s.regrade_ids,
                   CASE
                       WHEN s.student_id IS NOT NULL AND s.fully_graded THEN 'graded'
                       WHEN s.student_id IS NOT NULL                    THEN 'not_graded_yet'
                       WHEN a.due_at < {as_of}                          THEN 'missing'
                       ELSE 'not_due_yet'
                   END AS status
            FROM roster ro
            CROSS JOIN src.assessments a
            LEFT JOIN submitted_items s
                   ON s.student_id = ro.student_id AND s.assessment_id = a.assessment_id
        ),
        late AS (
            SELECT *,
                   CASE WHEN status = 'graded' AND submitted_at > due_at
                        THEN {day_rounding}(epoch(submitted_at - due_at) / 86400)::INT
                        ELSE 0 END AS days_late
            FROM base
        ),
        penalty AS (
            SELECT *,
                   round(least(days_late * {late['penalty_per_day']}, {late['max_penalty']})
                         * points_possible, 6) AS late_penalty_points
            FROM late
        )
        SELECT *,
               CASE status
                   WHEN 'graded'  THEN {floor_sql}
                   WHEN 'missing' THEN 0
               END AS final_points,
               status = 'graded' OR (status = 'missing' AND {counts_missing}) AS counts
        FROM penalty
    """)

    # Rule 5. Drop each student's lowest quiz by percentage, among the quizzes
    # that count, only if at least min_quizzes_counted count. Ties go to the
    # earlier quiz (all quizzes are worth 10, so the choice can't change a grade).
    con.execute(f"""
        CREATE TABLE items_final AS
        WITH ranked AS (
            SELECT *,
                   CASE WHEN category = 'quiz' AND counts THEN
                       row_number() OVER (PARTITION BY student_id, (category = 'quiz' AND counts)
                                          ORDER BY final_points / points_possible, due_at)
                   END AS quiz_rank,
                   count(*) FILTER (WHERE category = 'quiz' AND counts)
                       OVER (PARTITION BY student_id) AS quizzes_counting
            FROM items
        )
        SELECT *,
               coalesce(quiz_rank <= {drop['lowest_quizzes']}
                        AND quizzes_counting >= {drop['min_quizzes_counted']}
                        AND quiz_rank < quizzes_counting, false) AS dropped,
               counts AND NOT coalesce(quiz_rank <= {drop['lowest_quizzes']}
                        AND quizzes_counting >= {drop['min_quizzes_counted']}
                        AND quiz_rank < quizzes_counting, false) AS in_grade
        FROM ranked
    """)

    # Rule 6. Category score = points earned / points possible over counted items.
    con.execute("""
        CREATE TABLE categories AS
        SELECT student_id, category,
               sum(final_points)    FILTER (WHERE in_grade) AS points,
               sum(points_possible) FILTER (WHERE in_grade) AS possible,
               sum(final_points)    FILTER (WHERE in_grade)
                 / sum(points_possible) FILTER (WHERE in_grade) AS pct
        FROM items_final GROUP BY ALL
    """)

    # Rule 7. Weighted average; weights of empty categories are given to the rest.
    weight_rows = ", ".join(f"('{c}', {float(w[c])})" for c in CATEGORIES)
    con.execute(f"""
        CREATE TABLE weights AS
        SELECT c.student_id, c.category,
               CASE WHEN c.pct IS NULL THEN 0
                    ELSE w.weight / sum(CASE WHEN c.pct IS NULL THEN 0 ELSE w.weight END)
                                    OVER (PARTITION BY c.student_id) END AS weight_used
        FROM categories c JOIN (VALUES {weight_rows}) w(category, weight) USING (category)
    """)
    con.execute("""
        CREATE TABLE grades AS
        SELECT c.student_id, sum(coalesce(c.pct, 0) * wt.weight_used) * 100 AS grade
        FROM categories c JOIN weights wt USING (student_id, category)
        GROUP BY 1
    """)
    return con


# ---------------------------------------------------------------- outputs
GRADE_SQL = """
WITH cat AS (
    SELECT c.student_id,
           max(round(c.pct * 100, 2)) FILTER (WHERE c.category = 'quiz')       AS quiz_pct,
           max(c.points)              FILTER (WHERE c.category = 'quiz')       AS quiz_points,
           max(c.possible)            FILTER (WHERE c.category = 'quiz')       AS quiz_possible,
           max(round(w.weight_used, 4)) FILTER (WHERE c.category = 'quiz')     AS quiz_weight,
           max(round(c.pct * 100, 2)) FILTER (WHERE c.category = 'assignment') AS assignment_pct,
           max(c.points)              FILTER (WHERE c.category = 'assignment') AS assignment_points,
           max(c.possible)            FILTER (WHERE c.category = 'assignment') AS assignment_possible,
           max(round(w.weight_used, 4)) FILTER (WHERE c.category = 'assignment') AS assignment_weight,
           max(round(c.pct * 100, 2)) FILTER (WHERE c.category = 'midterm')    AS midterm_pct,
           max(c.points)              FILTER (WHERE c.category = 'midterm')    AS midterm_points,
           max(c.possible)            FILTER (WHERE c.category = 'midterm')    AS midterm_possible,
           max(round(w.weight_used, 4)) FILTER (WHERE c.category = 'midterm')  AS midterm_weight
    FROM categories c JOIN weights w USING (student_id, category)
    GROUP BY 1
),
lists AS (
    SELECT student_id,
           string_agg(assessment_id, ' ' ORDER BY due_at) FILTER (WHERE dropped) AS dropped_quiz,
           string_agg(assessment_id || ':' || days_late || 'd:-' || late_penalty_points, ' ' ORDER BY due_at)
               FILTER (WHERE days_late > 0) AS late_items,
           coalesce(sum(late_penalty_points) FILTER (WHERE in_grade), 0) AS late_penalty_points_in_grade,
           string_agg(regrade_ids, ' ' ORDER BY due_at) FILTER (WHERE regrade_ids IS NOT NULL) AS regrades,
           string_agg(assessment_id, ' ' ORDER BY due_at) FILTER (WHERE status = 'missing') AS missing_zero,
           string_agg(assessment_id, ' ' ORDER BY due_at) FILTER (WHERE status = 'not_graded_yet') AS not_graded_yet,
           string_agg(assessment_id, ' ' ORDER BY due_at) FILTER (WHERE status = 'not_due_yet') AS not_due_yet
    FROM items_final GROUP BY 1
)
SELECT e.student_id, e.section,
       CASE WHEN g.student_id IS NOT NULL THEN 'graded'
            WHEN e.status = 'dropped' THEN 'no grade: dropped the course'
            ELSE 'no grade: test account, not a student' END AS status,
       round(g.grade, 2) AS grade,
       cat.* EXCLUDE (student_id), lists.* EXCLUDE (student_id)
FROM src.enrollments e
LEFT JOIN grades g USING (student_id)
LEFT JOIN cat USING (student_id)
LEFT JOIN lists USING (student_id)
ORDER BY e.student_id
"""

ITEM_SQL = """
SELECT student_id, assessment_id, category, due_at, points_possible, status,
       submitted_at, days_late, raw_points, late_penalty_points, final_points,
       round(final_points / points_possible * 100, 2) AS pct,
       counts, dropped, in_grade, source_rows, regrade_ids
FROM items_final ORDER BY student_id, due_at
"""


def write_csv(con, sql, path):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    con.execute(f"COPY ({sql}) TO '{path}' (HEADER, DELIMITER ',')")


def compare(old_path, new_path):
    def read(p):
        with open(p, newline="") as f:
            return {r["student_id"]: r for r in csv.DictReader(f)}

    old, new = read(old_path), read(new_path)
    moved = []
    for sid in sorted(old.keys() | new.keys()):
        a, b = old.get(sid, {}).get("grade", ""), new.get(sid, {}).get("grade", "")
        if a != b and not (a and b and abs(float(a) - float(b)) < 0.005):
            moved.append((sid, a, b))
    n_graded = sum(1 for r in new.values() if r.get("status") == "graded")
    print(f"\n{len(moved)} of {n_graded} graded students changed ({old_path} -> {new_path})")
    if moved:
        print(f"{'student':<9}{'before':>9}{'after':>9}{'change':>9}")
        for sid, a, b in sorted(moved, key=lambda m: -abs(float(m[2] or 0) - float(m[1] or 0))):
            delta = f"{float(b) - float(a):+.2f}" if a and b else ""
            print(f"{sid:<9}{a:>9}{b:>9}{delta:>9}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--rules", default="rules.toml")
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE",
                    help="override one rule for this run, e.g. drop.lowest_quizzes=0")
    ap.add_argument("--out", default="grades.csv")
    ap.add_argument("--items", default=None,
                    help="item-level output (default: output/item_scores.csv when --out is grades.csv)")
    ap.add_argument("--compare", metavar="OLD_GRADES_CSV", help="list students whose grade changed")
    args = ap.parse_args()

    rules = load_rules(args.rules, args.set)
    total_w = sum(rules["weights"][c] for c in CATEGORIES)
    if abs(total_w - 1) > 1e-9:
        print(f"Note: weights add to {total_w:g}, not 1; each student's weights are rescaled to add to 1.")
    con = build(rules)
    write_csv(con, GRADE_SQL, args.out)
    items = args.items or ("output/item_scores.csv" if args.out == "grades.csv" else None)
    if items:
        write_csv(con, ITEM_SQL, items)
    n = con.execute("SELECT count(*), round(avg(grade), 2) FROM grades").fetchone()
    print(f"Wrote {args.out}: {n[0]} graded students, class mean {n[1]}"
          + (f"; item detail in {items}" if items else ""))
    if args.set:
        print("Rule changes for this run: " + ", ".join(args.set))
    if args.compare:
        compare(args.compare, args.out)


if __name__ == "__main__":
    main()
