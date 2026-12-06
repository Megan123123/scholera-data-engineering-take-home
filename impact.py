"""How much each data problem moves the numbers: the naive handling vs ours.

    python impact.py

Every figure in DATA_ISSUES.md's "effect" column comes from this script.
It reuses grade.py's pipeline and changes one thing at a time.
"""
import grade

BASE = grade.load_rules("rules.toml", [])


def run(overrides=()):
    return grade.build(grade.load_rules("rules.toml", list(overrides)))


def grades_of(con):
    return dict(con.execute("SELECT student_id, grade FROM grades").fetchall())


def summary(label, before, after):
    moved = {s: after[s] - before[s] for s in before.keys() & after.keys() if abs(after[s] - before[s]) > 0.005}
    biggest = sorted(moved.items(), key=lambda kv: (-round(abs(kv[1]), 2), kv[0]))[:3]
    print(f"{label}\n    {len(moved)} of {len(before)} grades change; largest: "
          + (", ".join(f"{s} {d:+.2f}" for s, d in biggest) or "none"))


con = run()
ours = grades_of(con)
print(f"Our grades: {len(ours)} students, class mean {sum(ours.values()) / len(ours):.2f}\n")

# 1. Regrades: summing both rows, or keeping the original score.
rows = con.execute("""
    SELECT g.student_id, g.old_score, g.new_score, w.weight_used, c.possible
    FROM src.regrades g
    JOIN weights w ON w.student_id = g.student_id AND w.category = 'midterm'
    JOIN categories c ON c.student_id = g.student_id AND c.category = 'midterm'
""").fetchall()
double = {s: ours[s] + 100 * w * old / pos for s, old, new, w, pos in rows if pos}
stale = {s: ours[s] - 100 * w * (new - old) / pos for s, old, new, w, pos in rows if pos}
summary("1. Regrades, if both rows were summed:", {s: ours[s] for s in double}, double)
summary("   Regrades, if the original score were kept:", {s: ours[s] for s in stale}, stale)
no_mid = [s for s, *_ , pos in rows if not pos]
if no_mid:
    print(f"    ({', '.join(no_mid)}: midterm not graded yet, so the regrade can't change the grade today)")

# 2. Test accounts graded as students.
with_tests = run(["population.exclude_students=[]"])
sec = with_tests.execute("""
    SELECT r.section, round(avg(g.grade), 2) AS mean_all,
           round(avg(g.grade) FILTER (WHERE g.student_id NOT IN ('s9001', 's9002')), 2) AS mean_students,
           count(*) AS n_all
    FROM grades g JOIN roster r USING (student_id) GROUP BY 1 ORDER BY 1
""").fetchall()
tg = with_tests.execute("SELECT student_id, round(grade, 2) FROM grades WHERE student_id IN ('s9001','s9002') ORDER BY 1").fetchall()
print(f"2. Test accounts, if graded: {tg}")
for s, a, b, n in sec:
    print(f"    section {s}: mean {b} without them, {a} with them (n={n})")

# 3. Suspected answer key.
summary("3. quiz3_q4 rescored with key C instead of B:", ours, grades_of(run(['what_if.answer_key_overrides={quiz3_q4="C"}'])))

# 4. Ungraded work counted as 0, or partly graded midterm summed as if complete.
zero = dict(ours)
partial = dict(ours)
for (sid,) in con.execute("SELECT DISTINCT student_id FROM items_final WHERE status = 'not_graded_yet'").fetchall():
    items = con.execute(f"""
        SELECT i.category, i.points_possible, i.final_points, i.in_grade, i.status, i.assessment_id
        FROM items_final i WHERE student_id = '{sid}'""").fetchall()
    for mode, store in (("zero", zero), ("partial", partial)):
        pts, pos = {}, {}
        for cat, possible, final, in_grade, status, aid in items:
            if status == "not_graded_yet":
                if mode == "partial" and cat == "assignment":
                    continue  # this variant only changes the partly graded midterms
                got = 0.0
                if mode == "partial" and cat != "assignment":
                    got = con.execute(f"SELECT coalesce(sum(score), 0) FROM latest_responses "
                                      f"WHERE student_id = '{sid}' AND assessment_id = '{aid}'").fetchone()[0]
                    got = float(got)
                pts[cat] = pts.get(cat, 0) + got
                pos[cat] = pos.get(cat, 0) + float(possible)
            elif in_grade:
                pts[cat] = pts.get(cat, 0) + float(final)
                pos[cat] = pos.get(cat, 0) + float(possible)
        w = {c: BASE["weights"][c] for c in pos}
        store[sid] = 100 * sum(w[c] / sum(w.values()) * pts[c] / pos[c] for c in pos)
summary("4. Not-yet-graded work counted as 0:", ours, zero)
summary("   Partly graded midterm summed as if complete (blank = 0):", ours, partial)

# 5. Partial days rounded down instead of up.
summary("5. Lateness rounded down (1 min late = 0 days):", ours, grades_of(run(["late.partial_day_counts_as_full=false"])))

# 6. Quiz 6 and Assignment 4 treated as missing (as if 'missing' ignored due dates).
summary("6. Not-yet-due quiz6 and hw4 counted as missing (0):", ours,
        grades_of(run(['as_of=2026-12-05 00:00:00'])))

# 7. Section C size.
print("7. Section sizes:", con.execute("SELECT section, count(*) FROM roster GROUP BY 1 ORDER BY 1").fetchall())
