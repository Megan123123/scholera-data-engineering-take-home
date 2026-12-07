"""Check grades.csv two ways. Exits non-zero if anything disagrees.

    python verify.py

Part A recomputes every grade from scratch in plain Python, reading the CSV
copies of the data (not the DuckDB file, not grade.py's SQL), and compares
item by item and grade by grade.

Part B checks totals and invariants on the outputs themselves: every source
row is accounted for, weights add to 1, category points add up, nothing
that shouldn't count is counted, and every regrade landed.
"""
import csv
import math
import sys
try:
    import tomllib  # Python 3.11+
except ModuleNotFoundError:  # Python 3.9/3.10: pip install tomli
    import tomli as tomllib
from collections import defaultdict
from datetime import datetime

with open("rules.toml", "rb") as f:
    RULES = tomllib.load(f)
AS_OF = datetime.fromisoformat(RULES["as_of"])
failures = []


def read(name):
    with open(f"data/{name}.csv", newline="") as f:
        return list(csv.DictReader(f))


def ts(value):
    return datetime.fromisoformat(value) if value else None


def check(label, ok, detail=""):
    print(f"[{'PASS' if ok else 'FAIL'}] {label}" + (f": {detail}" if detail and not ok else ""))
    if not ok:
        failures.append(label)


# ------------------------------------------------------------ load raw data
students = read("students")
enrollments = read("enrollments")
assessments = {a["assessment_id"]: a for a in read("assessments")}
questions = {q["question_id"]: q for q in read("questions")}
responses = read("responses")
submissions = read("assignment_submissions")
regrades = read("regrades")

excluded = set(RULES["population"]["exclude_students"])
roster = {e["student_id"] for e in enrollments if e["status"] == "active" and e["student_id"] not in excluded}

# ------------------------------------------------------------ Part A: recompute
# Most recent graded row per (student, question), ignoring anything after AS_OF.
by_sq = defaultdict(list)
for r in responses:
    if ts(r["submitted_at"]) <= AS_OF:
        by_sq[(r["student_id"], r["question_id"])].append(r)

latest = {}
for key, rows in by_sq.items():
    graded = [r for r in rows if r["score"] != "" and ts(r["graded_at"]) <= AS_OF]
    latest[key] = max(graded, key=lambda r: (ts(r["graded_at"]), r["response_id"])) if graded else rows[0] | {"score": ""}

late = RULES["late"]


def item_result(sid, aid):
    """Return (status, raw, days_late, final) for one student and one assessment."""
    a = assessments[aid]
    due, possible = ts(a["due_at"]), float(a["points_possible"])
    if a["category"] == "assignment":
        subs = [s for s in submissions if s["student_id"] == sid and s["assessment_id"] == aid
                and ts(s["submitted_at"]) <= AS_OF]
        if subs:
            s = max(subs, key=lambda s: s["submitted_at"])
            submitted = ts(s["submitted_at"])
            graded = s["score"] != "" and ts(s["graded_at"]) <= AS_OF
            raw = float(s["score"]) if graded else None
        else:
            submitted = None
    else:
        rows = [latest[(sid, qid)] for qid, q in questions.items()
                if q["assessment_id"] == aid and (sid, qid) in latest]
        if rows:
            submitted = max(ts(r["submitted_at"]) for r in rows)
            graded = all(r["score"] != "" for r in rows)
            raw = sum(float(r["score"]) for r in rows) if graded else None
        else:
            submitted = None
    if submitted is None:
        return ("missing", None, 0, 0.0) if due < AS_OF else ("not_due_yet", None, 0, None)
    if not graded:
        return ("not_graded_yet", None, 0, None)
    seconds_late = (submitted - due).total_seconds()
    days = 0
    if seconds_late > 0:
        days = math.ceil(seconds_late / 86400) if late["partial_day_counts_as_full"] else math.floor(seconds_late / 86400)
    penalty = min(days * late["penalty_per_day"], late["max_penalty"]) * possible
    final = raw - penalty
    if late["floor_at_zero"]:
        final = max(final, 0.0)
    return ("graded", raw, days, final)


expected_items, expected_grades = {}, {}
for sid in sorted(roster):
    items = {aid: item_result(sid, aid) for aid in assessments}
    expected_items.update({(sid, aid): v for aid, v in items.items()})
    counting = {aid for aid, v in items.items()
                if v[0] == "graded" or (v[0] == "missing" and RULES["missing"]["counts_as_zero"])}
    quizzes = sorted((aid for aid in counting if assessments[aid]["category"] == "quiz"),
                     key=lambda aid: (items[aid][3] / float(assessments[aid]["points_possible"]),
                                      assessments[aid]["due_at"]))
    n_drop = RULES["drop"]["lowest_quizzes"] if len(quizzes) >= RULES["drop"]["min_quizzes_counted"] else 0
    n_drop = min(n_drop, len(quizzes) - 1)
    counting -= set(quizzes[:n_drop])
    pct = {}
    for cat in ("quiz", "assignment", "midterm"):
        ids = [aid for aid in counting if assessments[aid]["category"] == cat]
        if ids:
            pct[cat] = sum(items[a][3] for a in ids) / sum(float(assessments[a]["points_possible"]) for a in ids)
    total_w = sum(RULES["weights"][c] for c in pct)
    expected_grades[sid] = 100 * sum(RULES["weights"][c] / total_w * p for c, p in pct.items())

with open("grades.csv", newline="") as f:
    out_grades = {r["student_id"]: r for r in csv.DictReader(f)}
with open("output/item_scores.csv", newline="") as f:
    out_items = {(r["student_id"], r["assessment_id"]): r for r in csv.DictReader(f)}

print("Part A: independent recomputation from the CSV files")
graded_ids = {s for s, r in out_grades.items() if r["status"] == "graded"}
check("same students get a grade", graded_ids == roster,
      f"only in grades.csv: {graded_ids - roster}, only in recompute: {roster - graded_ids}")
bad = [(s, out_grades[s]["grade"], round(g, 4)) for s, g in expected_grades.items()
       if s in out_grades and abs(float(out_grades[s]["grade"] or "nan") - g) > 0.005]
check(f"all {len(expected_grades)} grades match to the cent", not bad, str(bad[:10]))
bad = []
for key, (status, raw, days, final) in expected_items.items():
    o = out_items.get(key)
    if o is None or o["status"] != status or int(o["days_late"]) != days or \
            (final is None) != (o["final_points"] == "") or \
            (final is not None and abs(float(o["final_points"]) - final) > 1e-6):
        bad.append((key, (status, days, final), o and (o["status"], o["days_late"], o["final_points"])))
check(f"all {len(expected_items)} item rows match (status, days late, points)", not bad, str(bad[:10]))

# ------------------------------------------------------------ Part B: invariants
print("\nPart B: totals and invariants on the outputs")

# B1. Every response row is used, replaced by a regrade, or belongs to someone with no grade.
used = set()
for r in out_items.values():
    if r["category"] != "assignment" and r["source_rows"]:
        used.update(r["source_rows"].split())
regraded_pairs = {(g["student_id"], g["question_id"]) for g in regrades}
superseded = {r["response_id"] for r in responses
              if (r["student_id"], r["question_id"]) in regraded_pairs and r["response_id"] not in used
              and r["student_id"] in roster}
not_ours = {r["response_id"] for r in responses if r["student_id"] not in roster}
all_ids = {r["response_id"] for r in responses}
check("responses: used + superseded by regrade + no-grade accounts = all rows",
      used | superseded | not_ours == all_ids and not (used & superseded) and not (used & not_ours),
      f"{len(used)}+{len(superseded)}+{len(not_ours)} vs {len(all_ids)}")
print(f"       {len(used)} used + {len(superseded)} superseded + {len(not_ours)} from dropped/test accounts"
      f" = {len(used) + len(superseded) + len(not_ours)} of {len(all_ids)} rows")
sub_used = {r["source_rows"] for r in out_items.values() if r["category"] == "assignment" and r["source_rows"]}
sub_not_ours = {s["submission_id"] for s in submissions if s["student_id"] not in roster}
check("submissions: used + no-grade accounts = all rows",
      sub_used | sub_not_ours == {s["submission_id"] for s in submissions},
      f"{len(sub_used)}+{len(sub_not_ours)} vs {len(submissions)}")

# B2. Every regrade's new score is the score that was used.
resp_by_id = {r["response_id"]: r for r in responses}
used_score = {(resp_by_id[i]["student_id"], resp_by_id[i]["question_id"]): resp_by_id[i]["score"] for i in used}
bad = [g["regrade_id"] for g in regrades if g["student_id"] in roster
       and used_score.get((g["student_id"], g["question_id"])) != g["new_score"]]
check("every regrade's new_score is the score used", not bad, str(bad))

# B3. Weights add to 1; grade = sum(weight x category %) from grades.csv's own columns.
bad_w, bad_g = [], []
for sid in graded_ids:
    r = out_grades[sid]
    ws = [float(r[f"{c}_weight"] or 0) for c in ("quiz", "assignment", "midterm")]
    if abs(sum(ws) - 1) > 0.0005:
        bad_w.append(sid)
    recomputed = sum(float(r[f"{c}_weight"] or 0) * float(r[f"{c}_points"] or 0) / float(r[f"{c}_possible"] or 1)
                     for c in ("quiz", "assignment", "midterm")) * 100
    if abs(recomputed - float(r["grade"])) > 0.02:  # weights are rounded to 4 places in the CSV
        bad_g.append((sid, r["grade"], round(recomputed, 3)))
check("weights add to 1 for every graded student", not bad_w, str(bad_w))
check("grade = sum(weight x points/possible) using only grades.csv columns", not bad_g, str(bad_g))

# B4. Category points in grades.csv = sum of counted item rows.
bad = []
for sid in graded_ids:
    for cat in ("quiz", "assignment", "midterm"):
        rows = [r for (s, _), r in out_items.items() if s == sid and r["category"] == cat and r["in_grade"] == "true"]
        pts = sum(float(r["final_points"]) for r in rows)
        pos = sum(float(r["points_possible"]) for r in rows)
        g = out_grades[sid]
        if rows and (abs(pts - float(g[f"{cat}_points"])) > 1e-6 or abs(pos - float(g[f"{cat}_possible"])) > 1e-6):
            bad.append((sid, cat))
        if not rows and g[f"{cat}_points"] != "":
            bad.append((sid, cat, "should be empty"))
check("category points/possible = sum of counted item rows", not bad, str(bad[:10]))

# B5. Nothing counts that shouldn't; each student has one dropped quiz at most.
leaks = [k for k, r in out_items.items() if r["in_grade"] == "true" and r["status"] in ("not_due_yet", "not_graded_yet")]
check("no not-due or not-graded item is in a grade", not leaks, str(leaks[:10]))
zeros = [k for k, r in out_items.items() if r["status"] == "missing" and float(r["final_points"]) != 0]
check("missing work scores exactly 0", not zeros, str(zeros))
per_student = defaultdict(int)
for (s, _), r in out_items.items():
    per_student[s] += r["dropped"] == "true"
check("at most one quiz dropped per student", max(per_student.values()) <= RULES["drop"]["lowest_quizzes"])
check(f"every graded student has {len(assessments)} item rows",
      all(sum(1 for (s, _) in out_items if s == sid) == len(assessments) for sid in graded_ids))
check("every grade is between 0 and 100", all(0 <= float(out_grades[s]["grade"]) <= 100 for s in graded_ids))

print("\nAll checks passed." if not failures else f"\n{len(failures)} check(s) failed.")
sys.exit(1 if failures else 0)
