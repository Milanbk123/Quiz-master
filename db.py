import os
import sqlite3
import tempfile
from werkzeug.security import generate_password_hash

try:
    import mysql.connector
    from mysql.connector import Error as MySQLError
except ImportError:
    mysql = None

    class MySQLError(Exception):
        pass


BASE_DIR = os.path.dirname(os.path.abspath(__file__))
_default_sqlite_dir = (
    tempfile.gettempdir()
    if (os.getenv("VERCEL") or not os.access(BASE_DIR, os.W_OK))
    else BASE_DIR
)
SQLITE_PATH = os.path.join(_default_sqlite_dir, "quizmaster.db")
_sqlite_ready = False


class DatabaseError(Exception):
    """Unified database error across MySQL and SQLite backends."""


def _use_mysql():
    backend = os.getenv("DB_BACKEND", "auto").lower()
    if backend == "sqlite":
        return False
    if backend == "mysql":
        return mysql is not None
    # In 'auto' mode, use MySQL only when DB_HOST is explicitly provided and mysql-connector is installed.
    return bool(os.getenv("DB_HOST")) and mysql is not None


def _connect():
    if _use_mysql():
        try:
            conn = mysql.connector.connect(
                host=os.getenv("DB_HOST", "localhost"),
                user=os.getenv("DB_USER", "root"),
                password=os.getenv("DB_PASSWORD", ""),
                database=os.getenv("DB_NAME", "quizmaster"),
                port=int(os.getenv("DB_PORT", "3306")),
            )
            return conn, "mysql"
        except MySQLError as exc:
            if os.getenv("DB_BACKEND", "auto").lower() == "mysql":
                raise DatabaseError(str(exc)) from exc
    if not _sqlite_ready:
        init_local_db(force_sqlite=True)
    conn = sqlite3.connect(SQLITE_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn, "sqlite"


def query(sql, params=(), one=False, commit=False, return_lastrowid=False):
    conn, kind = _connect()
    try:
        if kind == "mysql":
            cur = conn.cursor(dictionary=True)
            cur.execute(sql, params)
            if commit:
                conn.commit()
                result = cur.lastrowid if return_lastrowid else None
            else:
                result = cur.fetchone() if one else cur.fetchall()
            cur.close()
            return result
        else:
            sqlite_sql = sql.replace("%s", "?")
            cur = conn.cursor()
            cur.execute(sqlite_sql, params)
            if commit:
                conn.commit()
                result = cur.lastrowid if return_lastrowid else None
            else:
                rows = cur.fetchone() if one else cur.fetchall()
                if one:
                    result = dict(rows) if rows is not None else None
                else:
                    result = [dict(r) for r in rows]
            cur.close()
            return result
    except (MySQLError, sqlite3.Error) as exc:
        raise DatabaseError(str(exc)) from exc
    finally:
        conn.close()


def init_local_db(force_sqlite=False):
    """Initialize SQLite schema and seed starter quizzes/questions when empty."""
    global _sqlite_ready
    if not force_sqlite and _use_mysql():
        return
    _sqlite_ready = True

    conn = sqlite3.connect(SQLITE_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()
    cur.executescript(
        """
        PRAGMA foreign_keys = ON;

        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'student' CHECK (role IN ('student', 'admin')),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS subjects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE
        );

        CREATE TABLE IF NOT EXISTS quizzes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            subject_id INTEGER NOT NULL,
            duration_minutes INTEGER NOT NULL DEFAULT 10,
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (subject_id) REFERENCES subjects(id)
        );

        CREATE TABLE IF NOT EXISTS questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            quiz_id INTEGER NOT NULL,
            question_text TEXT NOT NULL,
            option_a TEXT NOT NULL,
            option_b TEXT NOT NULL,
            option_c TEXT NOT NULL,
            option_d TEXT NOT NULL,
            correct_option TEXT NOT NULL CHECK (correct_option IN ('A', 'B', 'C', 'D')),
            FOREIGN KEY (quiz_id) REFERENCES quizzes(id) ON DELETE CASCADE
        );

        CREATE TABLE IF NOT EXISTS attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            quiz_id INTEGER NOT NULL,
            score INTEGER NOT NULL,
            total INTEGER NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (user_id) REFERENCES users(id),
            FOREIGN KEY (quiz_id) REFERENCES quizzes(id) ON DELETE CASCADE
        );
        """
    )

    # Seed subjects if empty
    for subj in ("Computer Science", "General Knowledge", "Programming"):
        cur.execute("INSERT OR IGNORE INTO subjects (name) VALUES (?)", (subj,))

    # Seed demo users if no users exist
    existing_users = cur.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    if existing_users == 0:
        demo_users = [
            ("Admin Coordinator", "admin@quizmaster.local", generate_password_hash("Admin@1234"), "admin"),
            ("Deboshmita Dutta Momo", "student@quizmaster.local", generate_password_hash("Student@1234"), "student"),
            ("Priya Patel", "priya@quizmaster.local", generate_password_hash("Student@1234"), "student"),
            ("Rohan Verma", "rohan@quizmaster.local", generate_password_hash("Student@1234"), "student"),
        ]
        cur.executemany(
            "INSERT INTO users (name, email, password_hash, role) VALUES (?, ?, ?, ?)",
            demo_users,
        )

    # Seed quizzes and questions if no quizzes exist
    existing_quizzes = cur.execute("SELECT COUNT(*) FROM quizzes").fetchone()[0]
    if existing_quizzes == 0:
        subj_map = {
            row["name"]: row["id"]
            for row in cur.execute("SELECT id, name FROM subjects").fetchall()
        }

        seed_quizzes = [
            (
                "Web & Python Fundamentals",
                subj_map["Programming"],
                10,
                [
                    (
                        "Which language runs natively in a web browser for client-side interactivity?",
                        "C",
                        "Java",
                        "JavaScript",
                        "Python",
                        "C",
                    ),
                    (
                        "In Flask, which decorator binds a URL path to a Python view function?",
                        "@app.route()",
                        "@app.url()",
                        "@flask.bind()",
                        "@route.map()",
                        "A",
                    ),
                    (
                        "Which Werkzeug helper securely verifies a hashed user password?",
                        "verify_password()",
                        "check_password_hash()",
                        "decode_hash()",
                        "match_secret()",
                        "B",
                    ),
                    (
                        "Why are parameterized SQL queries used instead of string concatenation?",
                        "To increase font readability",
                        "To compress database tables",
                        "To prevent SQL injection attacks",
                        "To bypass authentication",
                        "C",
                    ),
                    (
                        "Which HTTP status code indicates a successful GET response?",
                        "404",
                        "302",
                        "500",
                        "200",
                        "D",
                    ),
                    (
                        "In Python, which module is commonly used to shuffle quiz questions randomly?",
                        "random",
                        "math",
                        "csv",
                        "io",
                        "A",
                    ),
                ],
            ),
            (
                "Data Structures & DBMS Essentials",
                subj_map["Computer Science"],
                8,
                [
                    (
                        "Which data structure follows the Last-In, First-Out (LIFO) principle?",
                        "Queue",
                        "Stack",
                        "Linked List",
                        "Hash Table",
                        "B",
                    ),
                    (
                        "In MySQL, which constraint uniquely identifies each row in a table?",
                        "FOREIGN KEY",
                        "DEFAULT",
                        "PRIMARY KEY",
                        "CHECK",
                        "C",
                    ),
                    (
                        "What is the average-case time complexity of searching in a balanced binary search tree?",
                        "O(n^2)",
                        "O(1)",
                        "O(n)",
                        "O(log n)",
                        "D",
                    ),
                    (
                        "Which SQL clause filters grouped records after aggregation?",
                        "HAVING",
                        "WHERE",
                        "ORDER BY",
                        "DISTINCT",
                        "A",
                    ),
                    (
                        "Which normal form eliminates partial dependencies on a composite primary key?",
                        "1NF",
                        "2NF",
                        "UNF",
                        "0NF",
                        "B",
                    ),
                ],
            ),
            (
                "Tech & General Awareness Sprint",
                subj_map["General Knowledge"],
                5,
                [
                    (
                        "What does HTTP stand for?",
                        "HyperText Transfer Protocol",
                        "High Transmission Text Process",
                        "Host Transport Terminal Path",
                        "Hyperlink Text Tracking Program",
                        "A",
                    ),
                    (
                        "Which organization maintains the Python programming language?",
                        "W3C",
                        "Python Software Foundation",
                        "Apache Foundation",
                        "ECMA International",
                        "B",
                    ),
                    (
                        "Which file format uses comma-separated values for tabular data export?",
                        "JSON",
                        "YAML",
                        "CSV",
                        "XML",
                        "C",
                    ),
                    (
                        "What does DBMS stand for?",
                        "Digital Binary Memory System",
                        "Data Backup Management Server",
                        "Distributed Browser Messaging Service",
                        "Database Management System",
                        "D",
                    ),
                    (
                        "Which port is the default for MySQL database connections?",
                        "5432",
                        "3306",
                        "8080",
                        "27017",
                        "B",
                    ),
                ],
            ),
        ]

        quiz_ids = []
        for title, subject_id, duration, questions in seed_quizzes:
            cur.execute(
                "INSERT INTO quizzes (title, subject_id, duration_minutes, is_active) VALUES (?, ?, ?, 1)",
                (title, subject_id, min(10, max(1, duration))),
            )
            qid = cur.lastrowid
            quiz_ids.append((qid, len(questions)))
            for q_text, a, b, c, d, correct in questions:
                cur.execute(
                    """
                    INSERT INTO questions (quiz_id, question_text, option_a, option_b, option_c, option_d, correct_option)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (qid, q_text, a, b, c, d, correct),
                )

        # Seed sample attempts so leaderboard & student dashboard feel alive immediately
        student_rows = cur.execute("SELECT id, email FROM users WHERE role='student'").fetchall()
        user_by_email = {r["email"]: r["id"] for r in student_rows}
        if quiz_ids and user_by_email:
            sample_attempts = [
                (user_by_email.get("priya@quizmaster.local"), quiz_ids[0][0], 6, quiz_ids[0][1]),
                (user_by_email.get("priya@quizmaster.local"), quiz_ids[1][0], 4, quiz_ids[1][1]),
                (user_by_email.get("rohan@quizmaster.local"), quiz_ids[0][0], 5, quiz_ids[0][1]),
                (user_by_email.get("rohan@quizmaster.local"), quiz_ids[2][0], 5, quiz_ids[2][1]),
                (user_by_email.get("student@quizmaster.local"), quiz_ids[2][0], 4, quiz_ids[2][1]),
            ]
            for uid, qid, score, total in sample_attempts:
                if uid:
                    cur.execute(
                        "INSERT INTO attempts (user_id, quiz_id, score, total) VALUES (?, ?, ?, ?)",
                        (uid, qid, score, total),
                    )

    conn.commit()
    conn.close()
