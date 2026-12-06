"""Show one student's grade and every item behind it, from grades.csv and output/item_scores.csv.

    python show.py s1004
"""
import sys

import duckdb

sid = sys.argv[1] if len(sys.argv) > 1 else "s1004"
con = duckdb.connect()
con.sql(f"""
    SELECT student_id, grade,
           quiz_pct || '% x ' || quiz_weight AS quizzes,
           assignment_pct || '% x ' || assignment_weight AS assignments,
           coalesce(midterm_pct || '% x ' || midterm_weight, 'not counted yet') AS midterm,
           dropped_quiz, late_items, regrades, missing_zero, not_graded_yet, not_due_yet
    FROM read_csv('grades.csv', all_varchar = true) WHERE student_id = '{sid}'
""").show(max_width=250)
con.sql(f"""
    SELECT assessment_id AS item, status, days_late, raw_points AS raw, late_penalty_points AS penalty,
           final_points AS final, points_possible AS out_of,
           CASE WHEN dropped = 'true' THEN 'dropped quiz' WHEN in_grade = 'true' THEN 'yes' ELSE 'no' END AS counts,
           source_rows, regrade_ids
    FROM read_csv('output/item_scores.csv', all_varchar = true) WHERE student_id = '{sid}'
""").show(max_width=250, max_rows=20)
cur = con.execute(f"SELECT * FROM read_csv('grades.csv', all_varchar = true) WHERE student_id = '{sid}'")
g = dict(zip([d[0] for d in cur.description], cur.fetchone() or ()))
if g.get("grade"):
    parts = [f"{g[c + '_weight']} x {g[c + '_pct']}" for c in ("quiz", "assignment", "midterm") if g[c + "_pct"]]
    print(f"{sid} = " + " + ".join(parts) + f" = {g['grade']}")
