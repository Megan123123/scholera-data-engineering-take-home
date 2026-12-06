"""Topic and question analysis behind student_view.md and professor_view.md.

    python analysis.py [student_id]      # default student: s1018

Writes to output/:
  topic_by_student.csv   each student's score on each topic (graded questions only)
  topic_class.csv        class view per topic, with the "struggling" test applied
  question_stats.csv     per question: % correct, discrimination, most common answer
  needs_help.csv         students who meet the "needs help" definition, and why
  section_summary.csv    count, mean and median grade per section
and prints the student's topic table and item list.

Definitions (also written in professor_view.md):
  Topic score     points earned / points possible on that topic's graded questions,
                  latest score after regrades, before late penalties (lateness is not
                  about knowing the topic). quiz3_q4 is left out: its key looks wrong.
                  A topic needs at least 3 graded questions before we judge it
                  (heaps has 1 so far, so it is reported but not judged).
  Struggling      a topic where at least 1 in 3 students score below 60%.
  Needs help      current grade below 70%, or below 50% on 2 or more judged topics.
  Check in        not "needs help", but some past-due work was counted as 0.
"""
import sys

import grade

SUSPECT_QUESTIONS = ("quiz3_q4",)
SUSPECT = ", ".join(f"'{q}'" for q in SUSPECT_QUESTIONS)
MIN_QUESTIONS = 3
AS_OF = grade.load_rules("rules.toml", [])["as_of"]

con = grade.build(grade.load_rules("rules.toml", []))


def save(sql, name):
    grade.write_csv(con, sql, f"output/{name}.csv")


con.execute(f"""
    CREATE TABLE topic_by_student AS
    SELECT student_id, topic,
           count(*) AS questions, sum(score) AS points, sum(points) AS possible,
           round(100.0 * sum(score) / sum(points), 1) AS pct,
           count(*) >= {MIN_QUESTIONS} AS enough_evidence,
           string_agg(question_id || '=' || score || '/' || points, ' ' ORDER BY question_id) AS evidence
    FROM latest_responses
    WHERE score IS NOT NULL AND question_id NOT IN ({SUSPECT})
    GROUP BY ALL
""")
save("SELECT * FROM topic_by_student ORDER BY student_id, topic", "topic_by_student")

con.execute(f"""
    CREATE TABLE topic_class AS
    -- A topic is judged once it has MIN_QUESTIONS questions; the share below 60%
    -- is taken over students with at least that many graded questions on it.
    SELECT t.topic, q.questions_so_far, q.questions_so_far >= {MIN_QUESTIONS} AS judged,
           count(*) FILTER (WHERE enough_evidence) AS students,
           round(avg(pct), 1) AS mean_pct_everyone,
           round(avg(pct) FILTER (WHERE enough_evidence), 1) AS mean_pct,
           count(*) FILTER (WHERE enough_evidence AND pct < 60) AS students_below_60,
           round(100.0 * count(*) FILTER (WHERE enough_evidence AND pct < 60)
                 / nullif(count(*) FILTER (WHERE enough_evidence), 0), 1) AS share_below_60,
           q.questions_so_far >= {MIN_QUESTIONS}
             AND count(*) FILTER (WHERE enough_evidence AND pct < 60) * 3
                 >= count(*) FILTER (WHERE enough_evidence) AS struggling
    FROM topic_by_student t
    JOIN (SELECT topic, count(*) AS questions_so_far FROM src.questions
          WHERE question_id NOT IN ({SUSPECT})
            AND assessment_id IN (SELECT assessment_id FROM src.assessments WHERE due_at < TIMESTAMP '{AS_OF}')
          GROUP BY 1) q USING (topic)
    GROUP BY t.topic, q.questions_so_far
""")
save("SELECT * FROM topic_class ORDER BY judged DESC, share_below_60 DESC", "topic_class")

save(f"""
    WITH overall AS (
        SELECT student_id, sum(score) / sum(points) AS overall
        FROM latest_responses WHERE score IS NOT NULL GROUP BY 1)
    SELECT q.assessment_id, q.question_id, q.topic, q.kind, q.points, q.answer_key,
           count(l.score) AS graded, count(*) - count(l.score) AS ungraded,
           round(100.0 * avg(l.score / q.points), 1) AS pct_correct,
           round(corr(l.score / q.points, o.overall), 2) AS discrimination,
           CASE WHEN q.kind = 'multiple_choice' THEN mode(l.answer) END AS most_common_answer,
           CASE WHEN q.kind = 'multiple_choice'
                THEN round(100.0 * avg((l.answer = mode_answer)::INT), 1) END AS pct_most_common
    FROM src.questions q
    JOIN latest_responses l USING (question_id)
    LEFT JOIN overall o USING (student_id)
    LEFT JOIN (SELECT question_id, mode(answer) AS mode_answer FROM latest_responses GROUP BY 1) m
           USING (question_id)
    GROUP BY q.assessment_id, q.number, q.question_id, q.topic, q.kind, q.points, q.answer_key
    ORDER BY q.assessment_id, q.number
""", "question_stats")

con.execute("""
    CREATE TABLE needs_help AS
    WITH low_topics AS (
        SELECT student_id, count(*) AS n_low,
               string_agg(topic || ' ' || pct || '%', '; ' ORDER BY pct, topic) AS low_topics
        FROM topic_by_student WHERE pct < 50 AND enough_evidence GROUP BY 1),
    zeros AS (
        SELECT student_id, string_agg(assessment_id, ' ' ORDER BY due_at) AS missing
        FROM items_final WHERE status = 'missing' GROUP BY 1)
    SELECT r.student_id, r.section, round(g.grade, 2) AS grade,
           CASE WHEN g.grade < 70 OR coalesce(lt.n_low, 0) >= 2 THEN 'needs help' ELSE 'check in' END AS tier,
           concat_ws(' + ',
               CASE WHEN g.grade < 70 THEN 'grade below 70' END,
               CASE WHEN lt.n_low >= 2 THEN '2+ topics below 50%' END,
               CASE WHEN z.missing IS NOT NULL THEN 'missing work' END) AS reasons,
           lt.low_topics AS topics_below_50, z.missing AS missing_work_counted_as_0
    FROM roster r
    JOIN grades g USING (student_id)
    LEFT JOIN zeros z USING (student_id)
    LEFT JOIN low_topics lt USING (student_id)
    WHERE g.grade < 70 OR coalesce(lt.n_low, 0) >= 2 OR z.missing IS NOT NULL
""")
save("SELECT * FROM needs_help ORDER BY tier DESC, grade", "needs_help")

save("""
    SELECT r.section, count(*) AS students, round(avg(g.grade), 2) AS mean_grade,
           round(median(g.grade), 2) AS median_grade
    FROM roster r JOIN grades g USING (student_id)
    GROUP BY 1 ORDER BY 1
""", "section_summary")

# ---- console summary
sid = sys.argv[1] if len(sys.argv) > 1 else "s1018"
print("Class topics:")
con.sql("SELECT * FROM topic_class ORDER BY share_below_60 DESC").show()
print(f"{sid} by topic:")
con.sql(f"SELECT topic, questions, points, possible, pct, evidence FROM topic_by_student "
        f"WHERE student_id = '{sid}' ORDER BY pct").show(max_width=250)
print(f"{sid} items:")
con.sql(f"""SELECT assessment_id, status, submitted_at, days_late, raw_points, final_points,
                   points_possible, dropped, in_grade, source_rows
            FROM items_final WHERE student_id = '{sid}' ORDER BY due_at""").show(max_width=250)
print("Needs help:")
con.sql("SELECT * FROM needs_help ORDER BY tier DESC, grade").show(max_rows=60, max_width=250)
con.sql("SELECT * FROM read_csv('output/section_summary.csv')").show()
