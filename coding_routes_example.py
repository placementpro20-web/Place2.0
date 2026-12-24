"""
Illustrative route integration for PlacementPro.

Adapt this into your current app.py. Do not replace app.py with this file.
Expected existing objects:
    app, db, login_required
Adapt current_user_id() to your own session/user model.
The example uses SQLAlchemy Core queries to avoid requiring new ORM models.
"""
import os
import requests
from datetime import datetime, timedelta
from flask import render_template, request, redirect, url_for, flash, jsonify, session, abort
from sqlalchemy import text

JUDGE0_BASE_URL = os.getenv("JUDGE0_BASE_URL", "https://ce.judge0.com").rstrip("/")
JUDGE0_API_KEY = os.getenv("JUDGE0_API_KEY", "")
JUDGE0_API_HOST = os.getenv("JUDGE0_API_HOST", "")

# Add this helper to your app.py after adapting it to your actual login session.
def current_user_id():
    # CHANGE THIS to match your existing authentication system.
    # Examples: session.get("user_id") or current_user.id
    return session.get("user_id")


def register_coding_routes(app, db, login_required):
    """Call once after app/db/login_required have been created."""

    def judge_headers():
        headers = {"Content-Type": "application/json"}
        if JUDGE0_API_KEY:
            headers["X-RapidAPI-Key"] = JUDGE0_API_KEY
        if JUDGE0_API_HOST:
            headers["X-RapidAPI-Host"] = JUDGE0_API_HOST
        return headers

    @app.get("/coding")
    @login_required
    def coding_dashboard():
        return render_template("coding/index.html")

    @app.get("/coding/practice")
    @login_required
    def coding_questions():
        rows = db.session.execute(text("""
            SELECT id, title, slug, difficulty, topic
            FROM coding_questions
            WHERE is_active = 1
            ORDER BY id DESC
        """)).mappings().all()
        return render_template("coding/practice/questions.html", questions=rows)

    @app.get("/coding/practice/<int:question_id>")
    @login_required
    def coding_question_detail(question_id):
        question = db.session.execute(text("""
            SELECT id, title, difficulty, topic, problem_statement,
                   input_format, output_format, constraints_text,
                   sample_input, sample_output, starter_code
            FROM coding_questions WHERE id=:id AND is_active=1
        """), {"id": question_id}).mappings().first()
        if not question:
            abort(404)
        return render_template("coding/practice/question_details.html", question=question)

    @app.post("/api/coding/run")
    @login_required
    def coding_run():
        payload = request.get_json(silent=True) or {}
        source_code = (payload.get("source_code") or "").strip()
        language_id = payload.get("language_id")
        stdin = payload.get("stdin", "")
        if not source_code or not isinstance(language_id, int):
            return jsonify(error="Source code and a valid language are required."), 400

        # Only allow known Judge0 language IDs; expand after checking your Judge0 instance.
        allowed_language_ids = {50, 54, 62, 63, 71, 73, 74, 78, 82}
        if language_id not in allowed_language_ids:
            return jsonify(error="Unsupported language selection."), 400

        try:
            response = requests.post(
                f"{JUDGE0_BASE_URL}/submissions?base64_encoded=false&wait=true",
                headers=judge_headers(),
                json={"source_code": source_code, "language_id": language_id, "stdin": stdin},
                timeout=25
            )
            response.raise_for_status()
            result = response.json()
            return jsonify({
                "status": (result.get("status") or {}).get("description", "Unknown"),
                "stdout": result.get("stdout") or "",
                "stderr": result.get("stderr") or "",
                "compile_output": result.get("compile_output") or "",
                "time": result.get("time"),
                "memory": result.get("memory")
            })
        except requests.RequestException:
            app.logger.exception("Judge0 request failed")
            return jsonify(error="Code execution service is temporarily unavailable."), 502

    @app.get("/coding/technical-tests")
    @login_required
    def technical_tests():
        tests = db.session.execute(text("""
            SELECT id, title, description, category, difficulty,
                   duration_minutes, total_marks, pass_marks
            FROM technical_tests
            WHERE is_published=1
              AND (starts_at IS NULL OR starts_at <= NOW())
              AND (ends_at IS NULL OR ends_at >= NOW())
            ORDER BY id DESC
        """)).mappings().all()
        return render_template("coding/technical_test/index.html", tests=tests)

    @app.get("/coding/technical-tests/<int:test_id>/instructions")
    @login_required
    def technical_test_instructions(test_id):
        test = db.session.execute(text("""
            SELECT * FROM technical_tests WHERE id=:id AND is_published=1
        """), {"id": test_id}).mappings().first()
        if not test:
            abort(404)
        return render_template("coding/technical_test/instructions.html", test=test)

    @app.post("/coding/technical-tests/<int:test_id>/start")
    @login_required
    def technical_test_start(test_id):
        uid = current_user_id()
        if not uid:
            abort(403)
        test = db.session.execute(text("""
            SELECT id, duration_minutes FROM technical_tests
            WHERE id=:id AND is_published=1
        """), {"id": test_id}).mappings().first()
        if not test:
            abort(404)

        existing = db.session.execute(text("""
            SELECT id FROM technical_test_attempts
            WHERE test_id=:tid AND user_id=:uid AND status='In Progress'
            ORDER BY id DESC LIMIT 1
        """), {"tid": test_id, "uid": uid}).first()

        if existing:
            attempt_id = existing[0]
        else:
            result = db.session.execute(text("""
                INSERT INTO technical_test_attempts (test_id, user_id, started_at)
                VALUES (:tid, :uid, NOW())
            """), {"tid": test_id, "uid": uid})
            db.session.commit()
            attempt_id = result.lastrowid

        return redirect(url_for("technical_test_interface", attempt_id=attempt_id))

    @app.get("/coding/technical-tests/attempt/<int:attempt_id>")
    @login_required
    def technical_test_interface(attempt_id):
        uid = current_user_id()
        attempt = db.session.execute(text("""
            SELECT a.id AS attempt_id, a.started_at, a.status,
                   t.id AS test_id, t.title, t.duration_minutes, t.total_marks
            FROM technical_test_attempts a
            JOIN technical_tests t ON t.id=a.test_id
            WHERE a.id=:aid AND a.user_id=:uid
        """), {"aid": attempt_id, "uid": uid}).mappings().first()
        if not attempt:
            abort(404)
        questions = db.session.execute(text("""
            SELECT q.id, q.title, q.difficulty, q.topic, q.problem_statement,
                   q.sample_input, q.sample_output, tq.marks
            FROM technical_test_questions tq
            JOIN coding_questions q ON q.id=tq.question_id
            WHERE tq.test_id=:tid
            ORDER BY tq.question_order
        """), {"tid": attempt["test_id"]}).mappings().all()
        return render_template(
            "coding/technical_test/test_interface.html",
            attempt=attempt, questions=questions
        )

    @app.post("/coding/technical-tests/attempt/<int:attempt_id>/submit")
    @login_required
    def technical_test_submit(attempt_id):
        # This scaffold records submitted answers but does NOT award automatic marks.
        # Add server-side hidden-test evaluation before using this for real exams.
        uid = current_user_id()
        attempt = db.session.execute(text("""
            SELECT id, status FROM technical_test_attempts
            WHERE id=:aid AND user_id=:uid
        """), {"aid": attempt_id, "uid": uid}).mappings().first()
        if not attempt:
            abort(404)
        if attempt["status"] != "In Progress":
            return redirect(url_for("technical_test_result", attempt_id=attempt_id))

        answers = request.form
        for key, value in answers.items():
            if key.startswith("answer_"):
                try:
                    qid = int(key.split("_", 1)[1])
                except ValueError:
                    continue
                db.session.execute(text("""
                    INSERT INTO technical_test_answers
                        (attempt_id, question_id, answer_text)
                    VALUES (:aid, :qid, :answer)
                    ON DUPLICATE KEY UPDATE answer_text=VALUES(answer_text)
                """), {"aid": attempt_id, "qid": qid, "answer": value})
        db.session.execute(text("""
            UPDATE technical_test_attempts
            SET status='Submitted', submitted_at=NOW()
            WHERE id=:aid AND user_id=:uid
        """), {"aid": attempt_id, "uid": uid})
        db.session.commit()
        flash("Your test has been submitted. Evaluation will be available after grading is configured.", "success")
        return redirect(url_for("technical_test_result", attempt_id=attempt_id))

    @app.get("/coding/technical-tests/attempt/<int:attempt_id>/result")
    @login_required
    def technical_test_result(attempt_id):
        uid = current_user_id()
        result = db.session.execute(text("""
            SELECT a.*, t.title, t.total_marks
            FROM technical_test_attempts a
            JOIN technical_tests t ON t.id=a.test_id
            WHERE a.id=:aid AND a.user_id=:uid
        """), {"aid": attempt_id, "uid": uid}).mappings().first()
        if not result:
            abort(404)
        return render_template("coding/technical_test/result.html", result=result)

    return app
