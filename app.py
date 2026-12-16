import csv
import io
import os
import random
from functools import wraps

from flask import (
    Flask,
    flash,
    make_response,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from db import DatabaseError, init_local_db, query

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "quizmaster-dev-secret-change-me")
app.config["SESSION_COOKIE_HTTPONLY"] = True
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

init_local_db()


@app.route("/health")
def health():
    return {"status": "ok"}, 200


def login_required(role=None):
    def deco(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            if "user_id" not in session:
                return redirect(url_for("login"))
            if role and session.get("role") != role:
                flash("You do not have permission to view that page.", "error")
                return redirect(url_for("dashboard"))
            return fn(*args, **kwargs)

        return wrapped

    return deco


@app.route("/")
def home():
    stats = {"quizzes": 0, "questions": 0, "students": 0, "attempts": 0}
    try:
        q_cnt = query("SELECT COUNT(*) AS c FROM quizzes WHERE is_active = 1", one=True)
        qs_cnt = query("SELECT COUNT(*) AS c FROM questions", one=True)
        st_cnt = query("SELECT COUNT(*) AS c FROM users WHERE role = 'student'", one=True)
        at_cnt = query("SELECT COUNT(*) AS c FROM attempts", one=True)
        stats = {
            "quizzes": q_cnt["c"] if q_cnt else 0,
            "questions": qs_cnt["c"] if qs_cnt else 0,
            "students": st_cnt["c"] if st_cnt else 0,
            "attempts": at_cnt["c"] if at_cnt else 0,
        }
    except DatabaseError:
        pass
    return render_template("index.html", stats=stats)


@app.route("/register", methods=["GET", "POST"])
def register():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        if not name or not email or "@" not in email or len(password) < 8:
            flash(
                "Enter your name, a valid email, and a password of at least 8 characters.",
                "error",
            )
            return render_template("register.html")
        try:
            query(
                "INSERT INTO users (name, email, password_hash, role) VALUES (%s, %s, %s, 'student')",
                (name, email, generate_password_hash(password)),
                commit=True,
            )
            flash("Account created! Please sign in to start practising.", "success")
            return redirect(url_for("login"))
        except DatabaseError:
            flash("That email may already be registered. Please try another.", "error")
    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if "user_id" in session:
        return redirect(url_for("dashboard"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        try:
            user = query("SELECT * FROM users WHERE email = %s", (email,), one=True)
        except DatabaseError:
            flash("Database is not configured yet. Follow SETUP.md first.", "error")
            return render_template("login.html")
        if user and check_password_hash(user["password_hash"], password):
            session.clear()
            session.update(user_id=user["id"], name=user["name"], role=user["role"])
            flash(f"Welcome back, {user['name']}!", "success")
            return redirect(url_for("dashboard"))
        flash("Email or password is incorrect.", "error")
    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been signed out.", "success")
    return redirect(url_for("home"))


@app.route("/dashboard")
@login_required()
def dashboard():
    current_user = query(
        "SELECT name, role FROM users WHERE id = %s", (session["user_id"],), one=True
    )
    if not current_user:
        session.clear()
        return redirect(url_for("login"))
    session["name"] = current_user["name"]
    session["role"] = current_user["role"]

    if session["role"] == "admin":
        quizzes = query(
            """
            SELECT q.*, s.name AS subject_name,
                   (SELECT COUNT(*) FROM questions qs WHERE qs.quiz_id = q.id) AS question_count,
                   (SELECT COUNT(*) FROM attempts a WHERE a.quiz_id = q.id) AS attempt_count
            FROM quizzes q
            JOIN subjects s ON s.id = q.subject_id
            ORDER BY q.id DESC
            """
        )
        total_students = query(
            "SELECT COUNT(*) AS c FROM users WHERE role = 'student'", one=True
        )["c"]
        total_questions = query("SELECT COUNT(*) AS c FROM questions", one=True)["c"]
        total_attempts = query("SELECT COUNT(*) AS c FROM attempts", one=True)["c"]
        return render_template(
            "admin.html",
            quizzes=quizzes,
            total_students=total_students,
            total_questions=total_questions,
            total_attempts=total_attempts,
        )

    subject_filter = request.args.get("subject", "").strip()
    subjects = query("SELECT * FROM subjects ORDER BY name")

    quiz_sql = """
        SELECT q.*, s.name AS subject_name,
               (SELECT COUNT(*) FROM questions qs WHERE qs.quiz_id = q.id) AS question_count
        FROM quizzes q
        JOIN subjects s ON s.id = q.subject_id
        WHERE q.is_active = 1
          AND (SELECT COUNT(*) FROM questions qs WHERE qs.quiz_id = q.id) > 0
    """
    params = []
    if subject_filter and subject_filter.isdigit():
        quiz_sql += " AND q.subject_id = %s"
        params.append(int(subject_filter))
    quiz_sql += " ORDER BY q.id DESC"
    quizzes = query(quiz_sql, tuple(params))

    attempts = query(
        """
        SELECT a.id, a.score, a.total, a.created_at, q.title, s.name AS subject_name
        FROM attempts a
        JOIN quizzes q ON q.id = a.quiz_id
        JOIN subjects s ON s.id = q.subject_id
        WHERE a.user_id = %s
        ORDER BY a.id DESC
        LIMIT 12
        """,
        (session["user_id"],),
    )

    all_attempts = query(
        "SELECT score, total FROM attempts WHERE user_id = %s",
        (session["user_id"],),
    )
    total_attempts = len(all_attempts)
    avg_percent = 0
    best_percent = 0
    if total_attempts:
        percentages = [
            round((a["score"] / a["total"]) * 100) if a["total"] else 0
            for a in all_attempts
        ]
        avg_percent = round(sum(percentages) / total_attempts)
        best_percent = max(percentages)

    return render_template(
        "student.html",
        quizzes=quizzes,
        subjects=subjects,
        selected_subject=subject_filter,
        attempts=attempts,
        total_attempts=total_attempts,
        avg_percent=avg_percent,
        best_percent=best_percent,
    )


@app.route("/quiz/<int:quiz_id>")
@login_required("student")
def quiz(quiz_id):
    qz = query(
        """
        SELECT q.*, s.name AS subject_name
        FROM quizzes q
        JOIN subjects s ON s.id = q.subject_id
        WHERE q.id = %s AND q.is_active = 1
        """,
        (quiz_id,),
        one=True,
    )
    if not qz:
        flash("Quiz not found or not currently active.", "error")
        return redirect(url_for("dashboard"))

    questions = query(
        "SELECT id, question_text, option_a, option_b, option_c, option_d FROM questions WHERE quiz_id = %s",
        (quiz_id,),
    )
    if not questions:
        flash("This quiz has no questions yet.", "error")
        return redirect(url_for("dashboard"))

    # Enforce maximum 10-minute cap
    qz["duration_minutes"] = min(10, max(1, int(qz["duration_minutes"] or 10)))
    random.shuffle(questions)
    return render_template("quiz.html", quiz=qz, questions=questions)


@app.route("/submit/<int:quiz_id>", methods=["POST"])
@login_required("student")
def submit(quiz_id):
    qz = query(
        "SELECT * FROM quizzes WHERE id = %s AND is_active = 1", (quiz_id,), one=True
    )
    questions = query(
        "SELECT id, correct_option FROM questions WHERE quiz_id = %s", (quiz_id,)
    )
    if not qz or not questions:
        flash("This quiz is unavailable.", "error")
        return redirect(url_for("dashboard"))

    score = sum(
        1 for q in questions if request.form.get(str(q["id"])) == q["correct_option"]
    )
    attempt_id = query(
        "INSERT INTO attempts (user_id, quiz_id, score, total) VALUES (%s, %s, %s, %s)",
        (session["user_id"], quiz_id, score, len(questions)),
        commit=True,
        return_lastrowid=True,
    )
    return redirect(url_for("result", attempt_id=attempt_id))


@app.route("/result/<int:attempt_id>")
@login_required()
def result(attempt_id):
    attempt = query(
        """
        SELECT a.*, q.title, q.duration_minutes, s.name AS subject_name, u.name
        FROM attempts a
        JOIN quizzes q ON q.id = a.quiz_id
        JOIN subjects s ON s.id = q.subject_id
        JOIN users u ON u.id = a.user_id
        WHERE a.id = %s
        """,
        (attempt_id,),
        one=True,
    )
    if not attempt or (
        session["role"] != "admin" and attempt["user_id"] != session["user_id"]
    ):
        flash("Result not found.", "error")
        return redirect(url_for("dashboard"))

    percent = round((attempt["score"] / attempt["total"]) * 100) if attempt["total"] else 0
    return render_template("result.html", attempt=attempt, percent=percent)


@app.route("/leaderboard")
@login_required()
def leaderboard():
    rows = query(
        """
        SELECT u.id, u.name,
               SUM(a.score) AS points,
               SUM(a.total) AS possible_points,
               COUNT(a.id) AS attempts
        FROM attempts a
        JOIN users u ON u.id = a.user_id
        GROUP BY u.id, u.name
        ORDER BY points DESC, attempts ASC
        LIMIT 20
        """
    )
    for r in rows:
        r["points"] = int(r["points"] or 0)
        possible = int(r["possible_points"] or 0)
        r["accuracy"] = round((r["points"] / possible) * 100) if possible else 0
    return render_template("leaderboard.html", rows=rows)


@app.route("/admin/quiz", methods=["GET", "POST"])
@login_required("admin")
def create_quiz():
    subjects = query("SELECT * FROM subjects ORDER BY name")
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        subject_id = request.form.get("subject_id", "").strip()
        new_subject = request.form.get("new_subject", "").strip()
        raw_duration = request.form.get("duration", "10").strip()
        try:
            duration = min(10, max(1, int(raw_duration)))
        except ValueError:
            duration = 10

        if new_subject:
            existing = query(
                "SELECT id FROM subjects WHERE LOWER(name) = LOWER(%s)",
                (new_subject,),
                one=True,
            )
            if existing:
                subject_id = str(existing["id"])
            else:
                subject_id = str(
                    query(
                        "INSERT INTO subjects (name) VALUES (%s)",
                        (new_subject,),
                        commit=True,
                        return_lastrowid=True,
                    )
                )

        if not title or not subject_id or not str(subject_id).isdigit():
            flash("Please provide a quiz title and select or create a subject.", "error")
            return render_template("create_quiz.html", subjects=subjects)

        try:
            quiz_id = query(
                "INSERT INTO quizzes (title, subject_id, duration_minutes, is_active) VALUES (%s, %s, %s, 1)",
                (title, int(subject_id), duration),
                commit=True,
                return_lastrowid=True,
            )
        except DatabaseError:
            flash("Unable to create quiz. Please verify the selected subject.", "error")
            return render_template("create_quiz.html", subjects=subjects)
        flash("Quiz created! Now add questions below to make it ready for students.", "success")
        return redirect(url_for("manage_questions", quiz_id=quiz_id))

    return render_template("create_quiz.html", subjects=subjects)


@app.route("/admin/quiz/<int:quiz_id>/questions", methods=["GET", "POST"])
@login_required("admin")
def manage_questions(quiz_id):
    qz = query(
        """
        SELECT q.*, s.name AS subject_name
        FROM quizzes q
        JOIN subjects s ON s.id = q.subject_id
        WHERE q.id = %s
        """,
        (quiz_id,),
        one=True,
    )
    if not qz:
        flash("Quiz not found.", "error")
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        q_text = request.form.get("question_text", "").strip()
        opt_a = request.form.get("option_a", "").strip()
        opt_b = request.form.get("option_b", "").strip()
        opt_c = request.form.get("option_c", "").strip()
        opt_d = request.form.get("option_d", "").strip()
        correct = request.form.get("correct_option", "").strip().upper()

        if not all([q_text, opt_a, opt_b, opt_c, opt_d]) or correct not in {"A", "B", "C", "D"}:
            flash("Please fill in the question, all four options, and select the correct answer.", "error")
        else:
            query(
                """
                INSERT INTO questions (quiz_id, question_text, option_a, option_b, option_c, option_d, correct_option)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (quiz_id, q_text, opt_a, opt_b, opt_c, opt_d, correct),
                commit=True,
            )
            flash("Question added to quiz.", "success")
            return redirect(url_for("manage_questions", quiz_id=quiz_id))

    questions = query(
        "SELECT * FROM questions WHERE quiz_id = %s ORDER BY id ASC", (quiz_id,)
    )
    return render_template("manage_questions.html", quiz=qz, questions=questions)


@app.route("/admin/question/<int:question_id>/delete", methods=["POST"])
@login_required("admin")
def delete_question(question_id):
    row = query("SELECT quiz_id FROM questions WHERE id = %s", (question_id,), one=True)
    if row:
        query("DELETE FROM questions WHERE id = %s", (question_id,), commit=True)
        flash("Question removed.", "success")
        return redirect(url_for("manage_questions", quiz_id=row["quiz_id"]))
    return redirect(url_for("dashboard"))


@app.route("/admin/quiz/<int:quiz_id>/toggle", methods=["POST"])
@login_required("admin")
def toggle_quiz(quiz_id):
    qz = query("SELECT id, is_active FROM quizzes WHERE id = %s", (quiz_id,), one=True)
    if qz:
        new_state = 0 if qz["is_active"] else 1
        query("UPDATE quizzes SET is_active = %s WHERE id = %s", (new_state, quiz_id), commit=True)
        flash(
            "Quiz activated for students." if new_state else "Quiz paused from student view.",
            "success",
        )
    return redirect(url_for("dashboard"))


@app.route("/admin/quiz/<int:quiz_id>/delete", methods=["POST"])
@login_required("admin")
def delete_quiz(quiz_id):
    query("DELETE FROM attempts WHERE quiz_id = %s", (quiz_id,), commit=True)
    query("DELETE FROM quizzes WHERE id = %s", (quiz_id,), commit=True)
    flash("Quiz deleted.", "success")
    return redirect(url_for("dashboard"))


@app.route("/download/<int:attempt_id>")
@login_required()
def download(attempt_id):
    attempt = query(
        """
        SELECT a.*, q.title, u.name
        FROM attempts a
        JOIN quizzes q ON q.id = a.quiz_id
        JOIN users u ON u.id = a.user_id
        WHERE a.id = %s
        """,
        (attempt_id,),
        one=True,
    )
    if not attempt or (
        session["role"] != "admin" and attempt["user_id"] != session["user_id"]
    ):
        return redirect(url_for("dashboard"))

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Student", "Quiz", "Score", "Total", "Percentage", "Date"])
    percent = round((attempt["score"] / attempt["total"]) * 100) if attempt["total"] else 0
    writer.writerow(
        [
            attempt["name"],
            attempt["title"],
            attempt["score"],
            attempt["total"],
            f"{percent}%",
            attempt["created_at"],
        ]
    )
    response = make_response(output.getvalue())
    response.headers["Content-Type"] = "text/csv"
    response.headers["Content-Disposition"] = (
        f"attachment; filename=quiz-result-{attempt_id}.csv"
    )
    return response


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
