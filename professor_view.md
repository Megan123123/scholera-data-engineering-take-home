# CS 115: course view for the professor

*As of the November 20, 2026 export. 47 students have a grade (3 dropped students and 2 test accounts are left out; see DATA_ISSUES.md). Students are shown by ID only. Source tables: `output/topic_class.csv`, `output/question_stats.csv`, `output/needs_help.csv`, `grades.csv`.*

## The short version

1. **Recursion is where the class is stuck.** The six lowest-scoring questions in the course (leaving out one question with a suspect key) are all recursion questions.
2. **The key for Quiz 3, question 4 is probably wrong.** 36 of 46 students chose C; the key says B; and stronger students were *more* likely to "get it wrong."
3. **Grading is behind for 12 students,** and for 5 of them the whole midterm is missing from their grade because of one ungraded question.
4. **17 students need help now; 6 more should get a check-in** about missing work. One of them, s1044, has 100% on quizzes but never submitted the midterm.

## 1. Topics the class is struggling with

**Definition.** A student's topic score is points earned over points possible on that topic's graded quiz and midterm questions, after regrades and before late penalties (lateness isn't about understanding). A topic is **struggling** when **at least 1 in 3 students score below 60%** on it. A topic needs at least 3 questions before it's judged, and a student needs 3 graded questions on it to be counted.

| Topic | Questions so far | Class average | Students below 60% | Struggling? |
|---|---|---|---|---|
| **Recursion** | 6 | 61.1% | 21 of 46 (45.7%) | **Yes** |
| Trees | 3 | 77.6% | 14 of 45 (31.1%) | No, but close |
| Arrays | 4 | 78.4% | 11 of 47 (23.4%) | No |
| Stacks and queues | 5 | 78.8% | 9 of 46 (19.6%) | No |
| Big-O | 4 | 83.0% | 8 of 47 (17.0%) | No |
| Hashing | 5 | 81.5% | 7 of 47 (14.9%) | No |
| Linked lists | 6 | 80.2% | 5 of 45 (11.1%) | No |
| Heaps | 1 | 78.3% (everyone) | | Not judged yet |

**Recursion, in detail.** Share of students correct: midterm Q9 (written) 53.7%, Quiz 5 Q3 58.7%, midterm Q6 60.9%, Quiz 5 Q1 63.0%, Quiz 5 Q2 65.2%, Quiz 5 Q4 67.4%. The next-lowest question in the course, on any topic, is Quiz 2 Q2 at 71.1%. The difficulty shows up on both the quiz and the midterm, in multiple choice and written work, so it looks like the topic rather than one badly written question. Sorting (Quiz 6) and binary search trees (Assignment 4) both lean on recursion, so a review session before Nov 27 would land at the right time.

**Trees** sits just under the line on only 3 questions, so it's the one to watch on Assignment 4. Quiz 3 Q4 (suspect key) is left out of the topic numbers; with it included, trees would be 13 of 45 below 60% (28.9%), so the conclusion doesn't depend on that choice.

## 2. Things in the course that look wrong

**a. Quiz 3, Q4 answer key (trees).** The key is B. Answers from the 46 graded students: C 36, B 8, A 1, D 1. Students who chose C average 77.9% across all their questions; those who chose B average 66.3%. It's the only question with negative discrimination (-0.30; every other question is +0.13 or above). If the right answer is C, two ways to fix it, with their effect on current grades:

| Fix | Grades that change | Class mean |
|---|---|---|
| None (as recorded today) | | 76.03 |
| Rekey to C | 32: 27 up (most by +1.50), 5 down (by 1.50 to 2.14) | 76.76 |
| Accept B or C | 27 up, none down | 76.93 |

Either can be run without touching the data: `python grade.py --set 'what_if.answer_key_overrides={quiz3_q4="B|C"}' --out /tmp/fix.csv --compare grades.csv`.

**b. Midterm part (b) rubric.** 5 of the 6 regrades say "Partial credit missed on part (b)", across 4 different written questions (Q7, Q8, Q9, Q10), all regraded together on Nov 3. That looks like part (b) was graded inconsistently, not 5 one-off mistakes. Only students who asked got the point back. Re-checking part (b) for every written answer would be fairer than waiting for more requests.

**c. Grading backlog.**
- Midterm Q9 (written, recursion) is ungraded for 5 students: s1001, s1009, s1012, s1027, s1028. Everyone else's midterm was graded on Oct 25, 26 days before the export. Under the syllabus, an item with any ungraded part doesn't count yet, so **these 5 students have no midterm in their grade at all** and their quizzes and assignments are weighted up to fill the gap.
- Assignment 3 is ungraded for 7 of 47 students: s1013, s1018, s1019, s1024, s1034, s1040, s1041. The rest were graded by Nov 10.

**d. Two test accounts are on the roster as active students:** s9001 "Test Student" (section A) and s9002 "Sandbox TA" (section B). They have full sets of answers and would score 99.40 and 95.20, inflating section A's and B's averages by about 0.9 points each. Worth removing from the course roster in the LMS.

## 3. Who needs help

**Definition.**
- **Needs help:** current grade below 70%, **or** below 50% on 2 or more judged topics (at least 3 questions each).
- **Check in:** neither of those, but some past-due work was counted as 0.

**Needs help (17)**, lowest grade first:

| Student | Section | Grade | Why | Weakest topics |
|---|---|---|---|---|
| s1010 | A | 52.30 | grade, topics | linked lists 16.7%, recursion 33.3%, trees 33.3% |
| s1018 | A | 52.90 | grade, topics | recursion 11.1%, hashing 15.4%, stacks/queues 18.8% |
| s1017 | A | 55.97 | grade, topics | arrays 18.2%, hashing 30.8%, trees 41.7% |
| s1028 | B | 59.38 | grade | arrays 36.4% |
| s1042 | B | 62.50 | grade, topics | stacks/queues 43.8%, recursion 44.4%, arrays 45.5% |
| s1041 | B | 62.90 | grade, topics | hashing 30.8%, recursion 33.3% |
| s1021 | A | 63.07 | grade, topics | recursion 27.8%, hashing 30.8%, stacks/queues 37.5% |
| s1022 | A | 63.17 | grade, missing Assignment 3 | |
| s1045 | C | 64.07 | grade, topics | trees 41.7%, linked lists 44.4% |
| s1038 | B | 64.90 | grade | stacks/queues 25.0% |
| s1025 | B | 65.53 | grade, topics | arrays 18.2%, hashing 30.8% |
| s1044 | B | 66.13 | grade, **missed the midterm** | |
| s1008 | A | 68.33 | grade, topics | linked lists 33.3%, trees 41.7% |
| s1024 | A | 69.20 | grade, topics | arrays 18.2%, recursion 38.9% |
| s1039 | B | 69.67 | grade, topics, missing Quiz 2 | arrays 22.2%, big-O 25.0% |
| s1046 | C | 73.17 | topics | arrays 36.4%, recursion 44.4% |
| s1027 | B | 75.00 | topics | stacks/queues 37.5%, recursion 46.2% |

**s1044 is different from the rest:** 100% on quizzes and 90.33% on assignments, but no midterm submission, which counts as 0 for 30% of the grade. Without that zero they would be at 94.48%. Worth finding out whether this was an excused absence before treating it as a performance problem.

**Check in (6):** past-due work counted as 0, grade otherwise fine.
s1012 (Quiz 5), s1013 (Assignment 2), s1020 (Assignment 1), s1033 (Quiz 3), s1005 (Assignment 3), s1026 (Quiz 2). The missing quizzes are all currently absorbed by the dropped-quiz rule, so those students have no safety net left for Quiz 6. s1013 is a strong student (92.5% quizzes, 98% midterm) whose grade is 73.95 only because Assignment 2 is missing.
