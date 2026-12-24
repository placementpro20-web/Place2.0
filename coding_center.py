"""Register the Advanced Coding Center routes in the existing PlacementPro Flask app."""
from datetime import datetime, timedelta
from flask import render_template, request, redirect, url_for, flash, session
import pymysql


def register_coding_center(app, get_db_connection):
    def login_guard():
        if not session.get("user_id"):
            flash("Please login first.", "warning")
            return False
        return True

    @app.get("/coding-center")
    def coding_center_home():
        if not login_guard():
            return redirect(url_for("login"))
        conn = get_db_connection()
        try:
            cur = conn.cursor(pymysql.cursors.DictCursor)
            cur.execute("SELECT COUNT(*) AS total FROM coding_questions")
            problem_count = cur.fetchone()["total"]
            cur.execute("SELECT COUNT(*) AS total FROM pp_coding_subjects WHERE is_active=1")
            subject_count = cur.fetchone()["total"]
            cur.execute("SELECT COUNT(*) AS total FROM pp_coding_test_attempts WHERE user_id=%s", (session["user_id"],))
            attempt_count = cur.fetchone()["total"]
            return render_template("coding_center/home.html", problem_count=problem_count,
                                   subject_count=subject_count, attempt_count=attempt_count)
        except Exception:
            app.logger.exception("Coding Center home error")
            flash("Run the Advanced Coding database schema first.", "warning")
            return redirect(url_for("dashboard"))
        finally:
            conn.close()

    @app.get("/coding-center/practice")
    def coding_center_practice():
        if not login_guard():
            return redirect(url_for("login"))
        conn = get_db_connection()
        try:
            cur = conn.cursor(pymysql.cursors.DictCursor)
            search = request.args.get("search", "").strip()
            category = request.args.get("category", "").strip()
            difficulty = request.args.get("difficulty", "").strip()
            sql = "SELECT id,title,category,difficulty,description FROM coding_questions WHERE 1=1"
            args = []
            if search:
                sql += " AND (title LIKE %s OR description LIKE %s)"
                args.extend([f"%{search}%", f"%{search}%"])
            if category:
                sql += " AND category=%s"
                args.append(category)
            if difficulty:
                sql += " AND difficulty=%s"
                args.append(difficulty)
            sql += " ORDER BY id DESC LIMIT 200"
            cur.execute(sql, tuple(args))
            questions = cur.fetchall()
            cur.execute("SELECT DISTINCT category FROM coding_questions WHERE category IS NOT NULL AND category<>'' ORDER BY category")
            categories = [r["category"] for r in cur.fetchall()]
            return render_template("coding_center/practice.html", questions=questions,
                                   categories=categories, search=search,
                                   selected_category=category, selected_difficulty=difficulty)
        except Exception:
            app.logger.exception("Coding Center practice error")
            flash("Unable to load coding problems.", "danger")
            return redirect(url_for("coding_center_home"))
        finally:
            conn.close()

    @app.get("/coding-center/study")
    def coding_center_study():
        if not login_guard():
            return redirect(url_for("login"))
        conn = get_db_connection()
        try:
            cur = conn.cursor(pymysql.cursors.DictCursor)
            cur.execute("""SELECT s.*, COUNT(t.id) AS topic_count
                           FROM pp_coding_subjects s LEFT JOIN pp_coding_topics t
                           ON t.subject_id=s.id AND t.is_published=1
                           WHERE s.is_active=1 GROUP BY s.id ORDER BY s.sort_order,s.name""")
            subjects = cur.fetchall()
            return render_template("coding_center/study.html", subjects=subjects)
        except Exception:
            app.logger.exception("Coding study list error")
            flash("Unable to load study sets. Check that schema.sql has been imported.", "danger")
            return redirect(url_for("coding_center_home"))
        finally:
            conn.close()

    @app.get("/coding-center/study/<slug>")
    def coding_center_subject(slug):
        if not login_guard():
            return redirect(url_for("login"))
        conn = get_db_connection()
        try:
            cur = conn.cursor(pymysql.cursors.DictCursor)
            cur.execute("SELECT * FROM pp_coding_subjects WHERE slug=%s AND is_active=1", (slug,))
            subject = cur.fetchone()
            if not subject:
                flash("Subject not found.", "warning")
                return redirect(url_for("coding_center_study"))
            cur.execute("""SELECT t.*, COALESCE(p.status,'not_started') AS progress_status
                           FROM pp_coding_topics t LEFT JOIN pp_coding_study_progress p
                           ON p.topic_id=t.id AND p.user_id=%s
                           WHERE t.subject_id=%s AND t.is_published=1
                           ORDER BY t.sort_order,t.id""", (session["user_id"], subject["id"]))
            topics = cur.fetchall()
            return render_template("coding_center/subject.html", subject=subject, topics=topics)
        except Exception:
            app.logger.exception("Coding subject error")
            flash("Unable to load subject.", "danger")
            return redirect(url_for("coding_center_study"))
        finally:
            conn.close()

    @app.get("/coding-center/lesson/<int:topic_id>")
    def coding_center_lesson(topic_id):
        if not login_guard():
            return redirect(url_for("login"))
        conn = get_db_connection()
        try:
            cur = conn.cursor(pymysql.cursors.DictCursor)
            cur.execute("""SELECT t.*,s.name AS subject_name,s.slug AS subject_slug
                           FROM pp_coding_topics t JOIN pp_coding_subjects s ON s.id=t.subject_id
                           WHERE t.id=%s AND t.is_published=1""", (topic_id,))
            topic = cur.fetchone()
            if not topic:
                flash("Study topic not found.", "warning")
                return redirect(url_for("coding_center_study"))
            cur.execute("""INSERT INTO pp_coding_study_progress(user_id,topic_id,status)
                           VALUES(%s,%s,'started') ON DUPLICATE KEY UPDATE status=IF(status='completed','completed','started')""",
                        (session["user_id"], topic_id))
            conn.commit()
            return render_template("coding_center/lesson.html", topic=topic)
        except Exception:
            conn.rollback()
            app.logger.exception("Coding lesson error")
            flash("Unable to open lesson.", "danger")
            return redirect(url_for("coding_center_study"))
        finally:
            conn.close()

    @app.post("/coding-center/lesson/<int:topic_id>/complete")
    def coding_center_lesson_complete(topic_id):
        if not login_guard():
            return redirect(url_for("login"))
        conn = get_db_connection()
        try:
            cur = conn.cursor()
            cur.execute("""INSERT INTO pp_coding_study_progress(user_id,topic_id,status,completed_at)
                           VALUES(%s,%s,'completed',NOW())
                           ON DUPLICATE KEY UPDATE status='completed',completed_at=NOW()""",
                        (session["user_id"], topic_id))
            conn.commit()
            flash("Lesson marked as completed.", "success")
        except Exception:
            conn.rollback()
            app.logger.exception("Lesson progress update error")
            flash("Unable to save progress.", "danger")
        finally:
            conn.close()
        return redirect(url_for("coding_center_lesson", topic_id=topic_id))

    @app.get("/coding-center/technical-round")
    def coding_center_tests():
        if not login_guard():
            return redirect(url_for("login"))
        conn = get_db_connection()
        try:
            cur = conn.cursor(pymysql.cursors.DictCursor)
            cur.execute("""SELECT id,title,started_at,submitted_at,duration_minutes,total_questions,total_marks,score,status
                           FROM pp_coding_test_attempts WHERE user_id=%s ORDER BY id DESC LIMIT 10""", (session["user_id"],))
            attempts = cur.fetchall()
            cur.execute("SELECT COUNT(*) AS total FROM coding_questions")
            available = cur.fetchone()["total"]
            return render_template("coding_center/tests.html", attempts=attempts, available=available)
        except Exception:
            app.logger.exception("Technical round page error")
            flash("Unable to load technical rounds.", "danger")
            return redirect(url_for("coding_center_home"))
        finally:
            conn.close()

    @app.post("/coding-center/technical-round/start")
    def coding_center_test_start():
        if not login_guard():
            return redirect(url_for("login"))
        conn = get_db_connection()
        try:
            cur = conn.cursor(pymysql.cursors.DictCursor)
            cur.execute("SELECT id FROM coding_questions ORDER BY RAND() LIMIT 5")
            questions = cur.fetchall()
            if len(questions) < 5:
                flash("Technical Round ke liye database mein kam se kam 5 coding questions hone chahiye.", "warning")
                return redirect(url_for("coding_center_tests"))
            cur.execute("""INSERT INTO pp_coding_test_attempts
                           (user_id,title,started_at,duration_minutes,total_questions,total_marks,status)
                           VALUES(%s,'Random Technical Round',NOW(),45,5,50,'in_progress')""", (session["user_id"],))
            attempt_id = cur.lastrowid
            for order, q in enumerate(questions, start=1):
                cur.execute("""INSERT INTO pp_coding_test_attempt_questions
                               (attempt_id,question_id,question_order,marks) VALUES(%s,%s,%s,10)""",
                            (attempt_id, q["id"], order))
            conn.commit()
            return redirect(url_for("coding_center_test_attempt", attempt_id=attempt_id))
        except Exception:
            conn.rollback()
            app.logger.exception("Start random technical round error")
            flash("Unable to start technical round. Check coding database tables.", "danger")
            return redirect(url_for("coding_center_tests"))
        finally:
            conn.close()

    @app.get("/coding-center/technical-round/<int:attempt_id>")
    def coding_center_test_attempt(attempt_id):
        if not login_guard():
            return redirect(url_for("login"))
        conn = get_db_connection()
        try:
            cur = conn.cursor(pymysql.cursors.DictCursor)
            cur.execute("SELECT * FROM pp_coding_test_attempts WHERE id=%s AND user_id=%s", (attempt_id, session["user_id"]))
            attempt = cur.fetchone()
            if not attempt:
                flash("Test attempt not found.", "warning")
                return redirect(url_for("coding_center_tests"))
            if attempt["status"] != "in_progress":
                return redirect(url_for("coding_center_test_result", attempt_id=attempt_id))
            started = attempt["started_at"]
            if isinstance(started, str):
                started = datetime.strptime(started, "%Y-%m-%d %H:%M:%S")
            remaining = max(0, int((started + timedelta(minutes=attempt["duration_minutes"]) - datetime.now()).total_seconds()))
            if remaining == 0:
                return redirect(url_for("coding_center_test_submit", attempt_id=attempt_id))
            cur.execute("""SELECT q.id,q.title,q.category,q.difficulty,q.description,q.input_format,q.output_format,
                           a.language,a.source_code
                           FROM pp_coding_test_attempt_questions aq
                           JOIN coding_questions q ON q.id=aq.question_id
                           LEFT JOIN pp_coding_test_answers a ON a.attempt_id=aq.attempt_id AND a.question_id=aq.question_id
                           WHERE aq.attempt_id=%s ORDER BY aq.question_order""", (attempt_id,))
            questions = cur.fetchall()
            attempt["remaining_seconds"] = remaining
            return render_template("coding_center/test_attempt.html", attempt=attempt, questions=questions)
        except Exception:
            app.logger.exception("Technical round attempt page error")
            flash("Unable to open test.", "danger")
            return redirect(url_for("coding_center_tests"))
        finally:
            conn.close()

    @app.post("/coding-center/technical-round/<int:attempt_id>/save")
    def coding_center_test_save(attempt_id):
        if not login_guard():
            return redirect(url_for("login"))
        conn = get_db_connection()
        try:
            cur = conn.cursor(pymysql.cursors.DictCursor)
            cur.execute("SELECT id,status FROM pp_coding_test_attempts WHERE id=%s AND user_id=%s", (attempt_id, session["user_id"]))
            attempt = cur.fetchone()
            if not attempt or attempt["status"] != "in_progress":
                flash("This test is no longer active.", "warning")
                return redirect(url_for("coding_center_tests"))
            cur.execute("SELECT question_id FROM pp_coding_test_attempt_questions WHERE attempt_id=%s", (attempt_id,))
            allowed = {row["question_id"] for row in cur.fetchall()}
            for question_id in allowed:
                code = request.form.get(f"answer_{question_id}", "")[:50000]
                language = request.form.get(f"language_{question_id}", "python")[:40]
                cur.execute("""INSERT INTO pp_coding_test_answers(attempt_id,question_id,language,source_code)
                               VALUES(%s,%s,%s,%s)
                               ON DUPLICATE KEY UPDATE language=VALUES(language),source_code=VALUES(source_code)""",
                            (attempt_id, question_id, language, code))
            conn.commit()
            flash("Your answers have been saved.", "success")
        except Exception:
            conn.rollback()
            app.logger.exception("Save technical round answers error")
            flash("Unable to save answers.", "danger")
        finally:
            conn.close()
        return redirect(url_for("coding_center_test_attempt", attempt_id=attempt_id))

    @app.post("/coding-center/technical-round/<int:attempt_id>/submit")
    def coding_center_test_submit(attempt_id):
        if not login_guard():
            return redirect(url_for("login"))
        conn = get_db_connection()
        try:
            cur = conn.cursor(pymysql.cursors.DictCursor)
            cur.execute("SELECT * FROM pp_coding_test_attempts WHERE id=%s AND user_id=%s", (attempt_id, session["user_id"]))
            attempt = cur.fetchone()
            if not attempt:
                flash("Test attempt not found.", "warning")
                return redirect(url_for("coding_center_tests"))
            if attempt["status"] == "in_progress":
                cur.execute("UPDATE pp_coding_test_attempts SET status='pending_evaluation',submitted_at=NOW() WHERE id=%s", (attempt_id,))
                conn.commit()
            return redirect(url_for("coding_center_test_result", attempt_id=attempt_id))
        except Exception:
            conn.rollback()
            app.logger.exception("Submit technical round error")
            flash("Unable to submit test.", "danger")
            return redirect(url_for("coding_center_tests"))
        finally:
            conn.close()

    @app.get("/coding-center/technical-round/<int:attempt_id>/result")
    def coding_center_test_result(attempt_id):
        if not login_guard():
            return redirect(url_for("login"))
        conn = get_db_connection()
        try:
            cur = conn.cursor(pymysql.cursors.DictCursor)
            cur.execute("SELECT * FROM pp_coding_test_attempts WHERE id=%s AND user_id=%s", (attempt_id, session["user_id"]))
            result = cur.fetchone()
            if not result:
                flash("Result not found.", "warning")
                return redirect(url_for("coding_center_tests"))
            cur.execute("""SELECT q.title,q.category,q.difficulty,a.language,a.source_code,a.evaluation_status,a.marks_obtained
                           FROM pp_coding_test_attempt_questions aq JOIN coding_questions q ON q.id=aq.question_id
                           LEFT JOIN pp_coding_test_answers a ON a.attempt_id=aq.attempt_id AND a.question_id=aq.question_id
                           WHERE aq.attempt_id=%s ORDER BY aq.question_order""", (attempt_id,))
            answers = cur.fetchall()
            return render_template("coding_center/test_result.html", result=result, answers=answers)
        except Exception:
            app.logger.exception("Technical round result error")
            flash("Unable to load result.", "danger")
            return redirect(url_for("coding_center_tests"))
        finally:
            conn.close()
