# Report

```bash
pip install duckdb      # Python 3.11+
python grade.py         # grades.csv + output/item_scores.csv
python verify.py        # independent recomputation + invariants; exits 1 on any mismatch
python audit.py 1       # the rows behind data problem 1 (checks 1 to 10)
python impact.py        # how much each data problem moves grades
python analysis.py      # topic and question tables in output/
python grade.py --set late.penalty_per_day=0.05 --out /tmp/whatif.csv --compare grades.csv
```

Every rule value is in `rules.toml`; `data/` is opened read-only and was never edited.

## 1. Data problems

Full list with row ids: `DATA_ISSUES.md`. The ones that move grades, and by how much if handled naively (`output/impact.txt`):

| Problem | What I did | Naive handling would... |
|---|---|---|
| Regrades leave the old row in `responses` (6 answers, 12 rows) | Latest graded row per student and question | sum both: +2.40 for 3 students, +0.60 for 2 |
| Two test accounts enrolled as active (s9001 A, s9002 B) | Excluded; listed with no grade | grade them 99.40 and 95.20; A and B means +0.9 |
| Ungraded parts: midterm Q9 (5 students), Assignment 3 (7) | Whole item left out; empty category reweighted | as 0: 12 grades drop, up to 27.11 |
| 12 of 19 late items are under a day late | ceil to whole days; quizzes and midterm too | round down: 15 grades rise, up to 2.00 |
| Quiz 6 and Assignment 4 not due yet | Left out | count as missing: all 47 drop, up to 16.57 |
| Quiz 3 Q4 key probably wrong (36 of 46 chose C, key B) | Graded as recorded, flagged, what-if provided | rekey to C: 32 change (27 up, 5 down) |

Also found: dropped students' work is still in the export (left out of statistics); section C has 3 students (privacy risk for section averages); 5 of 6 regrades share one reason across 4 midterm questions (rubric problem); heaps has 1 question so far (not judged).

**Choices where the syllabus is silent** (all in `rules.toml` or noted in code):
an ungraded duplicate never overrides a graded score (doesn't occur here); a score can't go below 0 after penalty; a quiz's submission time is its sitting's `submitted_at`; a missing quiz counts as 0 and can be the dropped quiz; ties for the dropped quiz go to the earlier quiz (all quizzes are worth 10, so this can't change a grade); anything after the export time is ignored. Topic scores use scores before late penalties and leave out Quiz 3 Q4.

## 2. How I checked the grades

1. **Independent recomputation** (`verify.py`, part A). A second implementation in plain Python, reading the CSV files instead of DuckDB and sharing no code with `grade.py`. All 47 grades match to the cent, and all 517 item rows match on status, days late and points.
2. **Totals and invariants** (part B). All 1,731 response rows are accounted for: 1,615 used + 6 replaced by a regrade + 110 from dropped and test accounts. All 146 submissions likewise. Every regrade's `new_score` is the score used. Weights add to 1 for every student. Each grade equals the sum of weight × category % using only `grades.csv`'s own columns. Category totals equal their item rows. Nothing not-due or not-graded is counted.
3. **The checks can fail.** I changed one grade by 0.1, and separately added the old regrade row back into s1004's midterm; `verify.py` failed both times.
4. **By hand.** s1004, s1007, s1012 and s1018 worked from the raw rows, e.g. s1004: quizzes 8+8+8+8 = 32/40 (Quiz 3: 10 raw, 4 days late, -4, dropped); assignments 69 + (64 - 10) + 80 = 203/300; midterm 37/50 after rg006; 0.3 × 80 + 0.4 × 67.667 + 0.3 × 74 = 73.267.
5. **Every number in the pages** was checked against `grades.csv`, `output/*.csv` or a query before committing.

**Mistakes the AI tool made that these checks caught:**

- **Missed a test account.** It first looked for test accounts by searching names for "test" and found only s9001. Checking email domains instead turned up s9002 "Sandbox TA", which would have been graded and counted in section B. Fixed in commit `fabac15`.
- **An empty exclusion list graded nobody.** `NOT IN (NULL)` is never true, so a what-if with no exclusions silently returned zero students. Caught when `impact.py` printed an empty result. Fixed in commit `382dc52`.
- **A wrong claim in the professor page.** The draft said counting Quiz 3 Q4 would push "trees" over the struggling line. Recomputing showed the opposite (28.9% with it, 31.1% without). Rewritten before committing.
- **Wrong total in a student explanation.** The s1007 draft said 13 quiz points were missed; the rows show 12, and they also showed the more useful pattern (recursion, on both Quiz 5 and the midterm). Fixed before committing.
- **The struggling test first judged topics by per-student coverage**, which hid recursion (the clearest case) because a few students had too few recursion questions graded. Caught because the output contradicted the question-level numbers.

## 3. What I didn't do, and what I'd do next

- **No letter grades.** The syllabus gives no scale.
- **Didn't decide the Quiz 3 Q4 key.** That's the professor's call; the what-if shows both fixes.
- **No projection of final grades** beyond s1012's range (73.70 to 76.70 once Q9 is graded); Quiz 6 and Assignment 4 are unknown.
- **No assignment-level topic evidence.** Assignments have no questions or topic tags, so topic scores use quizzes and the midterm only; I mention assignment titles where they line up.
- **No tests beyond `verify.py`.** Next I'd add unit tests on small hand-made fixtures for each rule (exactly 24 h late, a tie for lowest quiz, a regrade on an ungraded item) so future exports with new edge cases fail loudly.
- **Next:** run the pipeline against each new export and diff it against the last one, so a grade that moves for a reason other than new grading gets flagged.
