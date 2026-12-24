import requests
from flask import render_template, request, redirect, url_for, flash, session, jsonify, current_app
from . import coding_bp, db_connection, login_required_view

@coding_bp.get("/")
@login_required_view
def index():
    conn = db_connection()
    try:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM coding_questions")
        coding_count = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM technical_tests WHERE is_active=1")
        test_count = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM interview_questions")
        interview_count = cur.fetchone()[0]
        return render_template("coding/index.html", coding_count=coding_count,
                               test_count=test_count, interview_count=interview_count)
    finally:
        conn.close()

@coding_bp.get("/practice")
@login_required_view
def practice():
    topic = request.args.get("topic", "").strip()
    difficulty = request.args.get("difficulty", "").strip()
    conn = db_connection()
    try:
        cur = conn.cursor()
        sql = """SELECT id,title,topic,difficulty,description
                 FROM coding_questions WHERE is_active=1"""
        args = []
        if topic:
            sql += " AND topic=%s"; args.append(topic)
        if difficulty:
            sql += " AND difficulty=%s"; args.append(difficulty)
        sql += " ORDER BY id DESC LIMIT 200"
        cur.execute(sql, tuple(args)); questions = cur.fetchall()
        cur.execute("SELECT DISTINCT topic FROM coding_questions WHERE is_active=1 ORDER BY topic")
        topics = [r[0] for r in cur.fetchall()]
        cur.execute("SELECT DISTINCT difficulty FROM coding_questions WHERE is_active=1 ORDER BY difficulty")
        levels = [r[0] for r in cur.fetchall()]
        return render_template("coding/practice.html", questions=questions, topics=topics,
                               levels=levels, selected_topic=topic, selected_difficulty=difficulty)
    finally:
        conn.close()

@coding_bp.get("/question/<int:question_id>")
@login_required_view
def question_detail(question_id):
    conn = db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""SELECT id,title,topic,difficulty,description,input_format,
                       output_format,sample_input,sample_output FROM coding_questions
                       WHERE id=%s AND is_active=1""", (question_id,))
        q = cur.fetchone()
        if not q:
            flash("Question not found.", "warning")
            return redirect(url_for("coding.practice"))
        return render_template("coding/question.html", q=q)
    finally:
        conn.close()

@coding_bp.get("/compiler")
@login_required_view
def compiler():
    return render_template("coding/compiler.html")

@coding_bp.post("/api/run")
@login_required_view
def run_code():
    data = request.get_json(silent=True) or {}
    source = data.get("code", "")
    language = data.get("language", "python")
    stdin = data.get("stdin", "")
    versions = {"python": "3.10.0", "java": "15.0.2", "c": "10.2.0",
                "cpp": "10.2.0", "javascript": "18.15.0"}
    if language not in versions:
        return jsonify(error="Unsupported language."), 400
    if not source.strip():
        return jsonify(error="Write some code first."), 400
    if len(source) > 50000 or len(stdin) > 10000:
        return jsonify(error="Code or input is too large."), 413
    try:
        response = requests.post(
            "https://emkc.org/api/v2/piston/execute",
            json={"language": language, "version": versions[language],
                  "files": [{"content": source}], "stdin": stdin},
            timeout=20
        )
        response.raise_for_status()
        result = response.json()
        run = result.get("run", {})
        compile_result = result.get("compile", {})
        return jsonify(output=run.get("output", ""),
                       stderr=run.get("stderr", ""),
                       compile_output=compile_result.get("output", ""),
                       code=run.get("code"))
    except requests.RequestException:
        current_app.logger.exception("Compiler API error")
        return jsonify(error="Compiler service is unavailable. Check internet and try again."), 502

@coding_bp.get("/interview")
@login_required_view
def interview():
    topic = request.args.get("topic", "").strip()
    conn = db_connection()
    try:
        cur = conn.cursor()
        sql = "SELECT id,topic,question,answer_hint FROM interview_questions WHERE is_active=1"
        args = []
        if topic:
            sql += " AND topic=%s"; args.append(topic)
        sql += " ORDER BY topic,id"
        cur.execute(sql, tuple(args)); questions = cur.fetchall()
        cur.execute("SELECT DISTINCT topic FROM interview_questions WHERE is_active=1 ORDER BY topic")
        topics = [r[0] for r in cur.fetchall()]
        return render_template("coding/interview.html", questions=questions, topics=topics,
                               selected_topic=topic)
    finally:
        conn.close()

@coding_bp.get("/tests")
@login_required_view
def tests():
    conn = db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""SELECT id,title,description,duration_minutes,total_marks,passing_marks
                       FROM technical_tests WHERE is_active=1 ORDER BY id DESC""")
        tests = cur.fetchall()
        return render_template("coding/tests.html", tests=tests)
    finally:
        conn.close()

@coding_bp.get("/tests/<int:test_id>/instructions")
@login_required_view
def instructions(test_id):
    conn = db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""SELECT id,title,description,duration_minutes,total_marks,passing_marks
                       FROM technical_tests WHERE id=%s AND is_active=1""", (test_id,))
        test = cur.fetchone()
        if not test:
            flash("Test not found.", "warning"); return redirect(url_for("coding.tests"))
        cur.execute("SELECT COUNT(*) FROM technical_test_questions WHERE test_id=%s", (test_id,))
        count = cur.fetchone()[0]
        return render_template("coding/instructions.html", test=test, question_count=count)
    finally:
        conn.close()

@coding_bp.post("/tests/<int:test_id>/start")
@login_required_view
def start_test(test_id):
    conn = db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""SELECT id FROM technical_tests WHERE id=%s AND is_active=1""", (test_id,))
        if not cur.fetchone():
            flash("Test not found.", "warning"); return redirect(url_for("coding.tests"))
        cur.execute("""INSERT INTO technical_test_attempts (user_id,test_id,status)
                       VALUES (%s,%s,'in_progress')""", (session["user_id"], test_id))
        attempt_id = cur.lastrowid
        conn.commit()
        return redirect(url_for("coding.test_interface", attempt_id=attempt_id))
    except Exception:
        conn.rollback(); raise
    finally:
        conn.close()

@coding_bp.get("/attempt/<int:attempt_id>")
@login_required_view
def test_interface(attempt_id):
    conn = db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""SELECT a.id,a.user_id,a.test_id,t.title,t.duration_minutes,t.total_marks
                       FROM technical_test_attempts a JOIN technical_tests t ON t.id=a.test_id
                       WHERE a.id=%s AND a.user_id=%s AND a.status='in_progress'""",
                    (attempt_id, session["user_id"]))
        attempt = cur.fetchone()
        if not attempt:
            flash("Test attempt not found or already submitted.", "warning")
            return redirect(url_for("coding.tests"))
        cur.execute("""SELECT id,question,option_a,option_b,option_c,option_d,marks
                       FROM technical_test_questions WHERE test_id=%s ORDER BY id""",
                    (attempt[2],))
        questions = cur.fetchall()
        return render_template("coding/test_interface.html", attempt=attempt, questions=questions)
    finally:
        conn.close()

@coding_bp.post("/attempt/<int:attempt_id>/submit")
@login_required_view
def submit_test(attempt_id):
    answers = request.form
    conn = db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""SELECT a.id,a.test_id,t.total_marks,t.passing_marks
                       FROM technical_test_attempts a JOIN technical_tests t ON t.id=a.test_id
                       WHERE a.id=%s AND a.user_id=%s AND a.status='in_progress'""",
                    (attempt_id, session["user_id"]))
        attempt = cur.fetchone()
        if not attempt:
            flash("Attempt is invalid or already submitted.", "warning")
            return redirect(url_for("coding.tests"))
        cur.execute("""SELECT id,correct_answer,marks FROM technical_test_questions
                       WHERE test_id=%s""", (attempt[1],))
        rows = cur.fetchall()
        score = correct = wrong = attempted = 0
        for qid, correct_answer, marks in rows:
            chosen = answers.get("q_" + str(qid), "")
            if chosen:
                attempted += 1
                if chosen.upper() == correct_answer.upper():
                    correct += 1; score += int(marks or 1)
                else:
                    wrong += 1
            cur.execute("""INSERT INTO technical_test_answers
                           (attempt_id,question_id,selected_answer,is_correct)
                           VALUES (%s,%s,%s,%s)""",
                        (attempt_id, qid, chosen or None,
                         1 if chosen and chosen.upper() == correct_answer.upper() else 0))
        status = "passed" if score >= int(attempt[3] or 0) else "failed"
        cur.execute("""UPDATE technical_test_attempts
                       SET score=%s,correct_answers=%s,wrong_answers=%s,
                           attempted_count=%s,status=%s,submitted_at=CURRENT_TIMESTAMP
                       WHERE id=%s""",
                    (score, correct, wrong, attempted, status, attempt_id))
        conn.commit()
        return redirect(url_for("coding.test_result", attempt_id=attempt_id))
    except Exception:
        conn.rollback(); raise
    finally:
        conn.close()

@coding_bp.get("/result/<int:attempt_id>")
@login_required_view
def test_result(attempt_id):
    conn = db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""SELECT a.id,t.title,a.score,t.total_marks,t.passing_marks,
                       a.correct_answers,a.wrong_answers,a.attempted_count,a.status,a.submitted_at
                       FROM technical_test_attempts a JOIN technical_tests t ON t.id=a.test_id
                       WHERE a.id=%s AND a.user_id=%s""", (attempt_id, session["user_id"]))
        result = cur.fetchone()
        if not result:
            flash("Result not found.", "warning"); return redirect(url_for("coding.tests"))
        return render_template("coding/test_result.html", result=result)
    finally:
        conn.close()

@coding_bp.get("/progress")
@login_required_view
def progress():
    conn = db_connection()
    try:
        cur = conn.cursor()
        cur.execute("""SELECT t.title,a.score,t.total_marks,a.correct_answers,a.wrong_answers,
                       a.status,a.submitted_at FROM technical_test_attempts a
                       JOIN technical_tests t ON t.id=a.test_id
                       WHERE a.user_id=%s AND a.status!='in_progress'
                       ORDER BY a.submitted_at DESC LIMIT 50""", (session["user_id"],))
        history = cur.fetchall()
        return render_template("coding/progress.html", history=history)
    finally:
        conn.close()
