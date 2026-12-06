# Data issues

Every problem I found in the export, the rows that show it, what I did, and how much it moves the numbers.
Evidence: `python audit.py N` prints the rows for check N. Effects: `python impact.py` (saved in `output/impact.txt`), which reruns the pipeline with one thing done the naive way.
Nothing in `data/` was edited.

## Problems that change grades

| # | Problem | Evidence | What I did | Effect if handled naively |
|---|---|---|---|---|
| 1 | **Regraded questions appear twice in `responses`.** Each of the 6 regrades left the original row and added a new one with the new score (12 rows for 6 answers). The schema doesn't say this. | `audit.py 1`. Example: s1004 `midterm_q7` has `r000896` (4, graded 10-25) and `r001877` (5, graded 11-04), matching `rg006` (4 to 5). | Keep the most recent graded row per student and question. `verify.py` checks that every used score equals the regrade's `new_score`. | Summing both rows adds **+2.40** to s1004, s1013, s1036 and **+0.60** to s1011, s1039. Keeping the original score instead takes **0.60** off each of them. (s1028's regrade can't move the grade yet: their midterm isn't fully graded.) |
| 2 | **Two test accounts are enrolled as active students.** `s9001` "Test Student" (section A) and `s9002` "Sandbox TA" (section B), both `@scholera-inc.com`; each has 35 responses and 3 submissions. Every real student is `@students.northfield.edu`. | `audit.py 2` | Excluded from grades and every class statistic (`rules.toml`, `population.exclude_students`). They appear in `grades.csv` with no grade and a reason. | They would get **99.40** and **95.20**, raising section A's mean from 75.87 to 76.81, section B's from 76.15 to 77.06, and the class mean from 76.03 to 76.90. |
| 3 | **Not-yet-graded work.** `midterm_q9` has no score for 5 students (s1001, s1009, s1012, s1027, s1028); everyone else's was graded on 10-25, 26 days before the export. `hw3` has no score for 7 students (s1013, s1018, s1019, s1024, s1034, s1040, s1041). | `audit.py 4` | Syllabus rule 4: the whole item is left out, not 0. For the 5 students, the midterm's 30% is spread over quizzes and assignments (weights 0.4286 and 0.5714). | Counting them as 0 lowers **12** grades, by up to **27.11** (s1001). Summing the graded midterm questions as if the exam were complete lowers **5** grades, by up to **7.50** (s1027). |
| 4 | **Most late work is under one day late.** 19 items were late; 12 of them by less than 24 hours (e.g. s1002 `hw2`, 2h48m). | `audit.py 5` | Syllabus rule 2: any part of a day is a full day, so ceil(hours / 24). Quizzes and the midterm are penalized too, not just assignments. 17 late items are graded and penalized; s1034's and s1041's late `hw3` aren't graded yet. | Rounding down instead would raise **15** grades, by up to **2.00** (s1034). |
| 5 | **Quiz 6 and Assignment 4 are not due yet** (11-27 and 12-04, export is 11-20). Nobody has submitted them. | `audit.py 10` | Status `not_due_yet`; left out. Rule 3 applies only after the due date. | Treating "no submission" as 0 regardless of due date lowers **all 47** grades, by up to **16.57** (s1012). |
| 6 | **The answer key for `quiz3_q4` looks wrong.** Key is B. 36 of 46 students chose C and 8 chose B. Students who chose C average 77.9% across all questions; those who chose B average 66.3%. It is the only question where stronger students do worse (discrimination -0.30; every other question is +0.13 or higher). | `audit.py 3`, `output/question_stats.csv` | Graded as recorded: the syllabus says to use the scores, and the data can't be edited. Flagged for the professor. Left out of topic analysis so it doesn't make "trees" look weaker than it is. | Rekeyed to C: **32** grades change (27 up, mostly +1.50; 5 down, e.g. s1028 -2.14), class mean 76.03 to 76.76. Accepting B or C: **27** up, none down, mean 76.93. Run with `--set 'what_if.answer_key_overrides={quiz3_q4="C"}'`. |

## Problems that don't change grades but matter for the pages

| # | Problem | Evidence | What I did |
|---|---|---|---|
| 7 | **Dropped students still have work in the export.** s1100, s1101, s1102: 40 responses and 3 submissions, all before they dropped. | `audit.py 6` | No grade (syllabus). Left out of topic and question statistics. |
| 8 | **Section C has 3 students** (A: 24, B: 20). A section average for C is close to individual grades. | `audit.py 7` | Raised in `reply_to_professor.md`. |
| 9 | **5 of the 6 regrades have the same reason** ("Partial credit missed on part (b)") on 4 different written midterm questions (q7 to q10), all regraded at 11-03 16:00. | `audit.py 8` | Looks like part (b) of the rubric was applied inconsistently. Students who didn't ask may be under-credited. Raised in `professor_view.md`. |
| 10 | **9 past-due items with no submission** (5 assignments or the midterm, 4 quizzes). | `audit.py 9` | Counted as 0 (rule 3). All 4 missing quizzes became that student's dropped quiz, so today only the 5 non-quiz zeros affect grades. Listed in `professor_view.md` under "check in". |
| 11 | **Heaps has one question so far** (`quiz5_q5`, inside the Recursion quiz). | `output/question_stats.csv` | Too little evidence to call anyone weak or strong on heaps; reported, not judged. |

## Checked and fine

Every quiz's and the midterm's question points add up to `points_possible`. Every multiple-choice score agrees with the recorded key. No student answered a quiz only partly, no student has two submissions for one assignment, and each sitting has one `submitted_at`. Nothing was submitted or graded after the export time. The DuckDB tables and the CSV files are identical, row for row.
