"""
LogicLens AI - Main Flask Application
--------------------------------------
A platform that evaluates HOW a candidate thinks (logic, reasoning,
problem solving, creativity) rather than just checking a final answer.

Run with: python app.py
"""

import os
import json
import sqlite3
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from werkzeug.security import generate_password_hash, check_password_hash

# Optional: Gemini API for AI evaluation.
# Wrapped in try/except so the app still runs (with placeholder scores)
# even if the package or API key isn't set up yet.
try:
    import google.generativeai as genai
    GENAI_AVAILABLE = True
except ImportError:
    GENAI_AVAILABLE = False

# --------------------------------------------------------------------------
# APP CONFIG
# --------------------------------------------------------------------------
app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-key-change-this")

DB_PATH = os.path.join(os.path.dirname(__file__), "database", "logiclens.db")
SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "database", "schema.sql")

# Set your Gemini API key as an environment variable before running:
#   export GEMINI_API_KEY="your_key_here"
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "")
if GEMINI_API_KEY and GENAI_AVAILABLE:
    genai.configure(api_key=GEMINI_API_KEY)


# --------------------------------------------------------------------------
# DATABASE HELPERS
# --------------------------------------------------------------------------
def get_db():
    """Open a new database connection with row access by column name."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Create tables and seed questions if the database doesn't exist yet."""
    is_new = not os.path.exists(DB_PATH)
    conn = get_db()
    with open(SCHEMA_PATH, "r") as f:
        schema = f.read()

    if is_new:
        conn.executescript(schema)
        conn.commit()
    conn.close()


# --------------------------------------------------------------------------
# AUTH HELPERS
# --------------------------------------------------------------------------
def login_required(view_func):
    """Decorator to protect routes that need a logged-in user."""
    @wraps(view_func)
    def wrapped(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to continue.", "error")
            return redirect(url_for("login"))
        return view_func(*args, **kwargs)
    return wrapped


# --------------------------------------------------------------------------
# AI EVALUATION LOGIC
# --------------------------------------------------------------------------
def evaluate_with_ai(qa_pairs):
    """
    Send all 5 question-answer pairs to Gemini and get back structured
    scoring across 4 dimensions + written feedback.

    qa_pairs: list of dicts [{"question": ..., "answer": ...}, ...]
    Returns: dict with scores + feedback
    """
    prompt = build_evaluation_prompt(qa_pairs)

    # If no API key is configured (or the package isn't installed), fall
    # back to a safe placeholder so the app still runs end-to-end during
    # setup/demo without crashing.
    if not GEMINI_API_KEY or not GENAI_AVAILABLE:
        return {
            "logical_score": 7,
            "problem_solving_score": 7,
            "communication_score": 7,
            "creativity_score": 7,
            "overall_score": 7.0,
            "feedback": (
                "AI evaluation is not configured yet. Set the GEMINI_API_KEY "
                "environment variable to enable real AI-powered feedback. "
                "This is placeholder scoring so you can test the full flow."
            ),
        }

    try:
        model = genai.GenerativeModel("gemini-1.5-flash")
        response = model.generate_content(prompt)
        return parse_ai_response(response.text)
    except Exception as e:
        # Never let an API failure break the user's result page
        return {
            "logical_score": 0,
            "problem_solving_score": 0,
            "communication_score": 0,
            "creativity_score": 0,
            "overall_score": 0.0,
            "feedback": f"AI evaluation failed: {str(e)}",
        }


def build_evaluation_prompt(qa_pairs):
    """Construct the prompt that instructs the AI how to evaluate reasoning."""
    qa_text = ""
    for i, pair in enumerate(qa_pairs, start=1):
        qa_text += f"\nQuestion {i}: {pair['question']}\nCandidate's Answer: {pair['answer']}\n"

    prompt = f"""
You are an expert interview assessor. Evaluate the candidate's THINKING
PROCESS below, not just whether the final answer is technically correct.

{qa_text}

Score the candidate from 1 to 10 on each of these dimensions:
1. Logical Thinking - did they reason step by step and follow sound logic?
2. Problem Solving - did they break the problem down and consider options?
3. Communication - is their explanation clear and easy to follow?
4. Creativity - did they show original or thoughtful approaches?

Then write a short feedback paragraph (3-5 sentences) that is specific and
constructive. Never just say "correct" or "wrong" - explain the quality of
their reasoning.

Respond ONLY in this exact JSON format, no other text:
{{
  "logical_score": <int 1-10>,
  "problem_solving_score": <int 1-10>,
  "communication_score": <int 1-10>,
  "creativity_score": <int 1-10>,
  "feedback": "<3-5 sentence paragraph>"
}}
"""
    return prompt


def parse_ai_response(raw_text):
    """Parse the AI's JSON response safely, with a fallback if it misbehaves."""
    try:
        # Strip markdown code fences if the model adds them
        cleaned = raw_text.strip().replace("```json", "").replace("```", "").strip()
        data = json.loads(cleaned)

        logical = int(data.get("logical_score", 0))
        problem = int(data.get("problem_solving_score", 0))
        comm = int(data.get("communication_score", 0))
        creativity = int(data.get("creativity_score", 0))
        overall = round((logical + problem + comm + creativity) / 4, 1)

        return {
            "logical_score": logical,
            "problem_solving_score": problem,
            "communication_score": comm,
            "creativity_score": creativity,
            "overall_score": overall,
            "feedback": data.get("feedback", "No feedback returned."),
        }
    except Exception:
        return {
            "logical_score": 0,
            "problem_solving_score": 0,
            "communication_score": 0,
            "creativity_score": 0,
            "overall_score": 0.0,
            "feedback": "Could not parse AI response. Please try again.",
        }


# --------------------------------------------------------------------------
# ROUTES: AUTH
# --------------------------------------------------------------------------
@app.route("/")
def index():
    if "user_id" in session:
        return redirect(url_for("home"))
    return redirect(url_for("login"))


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not name or not email or not password:
            flash("All fields are required.", "error")
            return redirect(url_for("register"))

        conn = get_db()
        existing = conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing:
            conn.close()
            flash("An account with this email already exists.", "error")
            return redirect(url_for("register"))

        password_hash = generate_password_hash(password)
        conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            (name, email, password_hash),
        )
        conn.commit()
        conn.close()

        flash("Registration successful! Please log in.", "success")
        return redirect(url_for("login"))

    return render_template("register.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        conn = get_db()
        user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
        conn.close()

        if user and check_password_hash(user["password_hash"], password):
            session["user_id"] = user["id"]
            session["user_name"] = user["name"]
            return redirect(url_for("home"))

        flash("Invalid email or password.", "error")
        return redirect(url_for("login"))

    return render_template("login.html")


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("login"))


# --------------------------------------------------------------------------
# ROUTES: HOME
# --------------------------------------------------------------------------
@app.route("/home")
@login_required
def home():
    return render_template("home.html", user_name=session.get("user_name"))


# --------------------------------------------------------------------------
# ROUTES: ASSESSMENT
# --------------------------------------------------------------------------
@app.route("/assessment")
@login_required
def assessment():
    conn = get_db()
    questions = conn.execute(
        "SELECT id, question_text, question_order FROM questions ORDER BY question_order"
    ).fetchall()
    conn.close()

    questions_list = [dict(q) for q in questions]
    return render_template("assessment.html", questions=questions_list)


@app.route("/submit_assessment", methods=["POST"])
@login_required
def submit_assessment():
    """Receives all 5 answers, runs AI evaluation, saves result, redirects to result page."""
    data = request.get_json()
    answers = data.get("answers", {})  # { "1": "answer text", "2": "...", ... }

    conn = get_db()
    questions = conn.execute(
        "SELECT id, question_text, question_order FROM questions ORDER BY question_order"
    ).fetchall()

    qa_pairs = []
    for q in questions:
        qa_pairs.append({
            "question": q["question_text"],
            "answer": answers.get(str(q["id"]), "").strip() or "(no answer provided)",
        })

    # Run AI evaluation
    evaluation = evaluate_with_ai(qa_pairs)

    # Save result
    conn.execute(
        """INSERT INTO results
           (user_id, answers_json, logical_score, problem_solving_score,
            communication_score, creativity_score, overall_score, feedback)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (
            session["user_id"],
            json.dumps(qa_pairs),
            evaluation["logical_score"],
            evaluation["problem_solving_score"],
            evaluation["communication_score"],
            evaluation["creativity_score"],
            evaluation["overall_score"],
            evaluation["feedback"],
        ),
    )
    conn.commit()
    result_id = conn.execute("SELECT last_insert_rowid() as id").fetchone()["id"]
    conn.close()

    return jsonify({"success": True, "result_id": result_id})


# --------------------------------------------------------------------------
# ROUTES: RESULT
# --------------------------------------------------------------------------
@app.route("/result/<int:result_id>")
@login_required
def result(result_id):
    conn = get_db()
    row = conn.execute(
        "SELECT * FROM results WHERE id = ? AND user_id = ?",
        (result_id, session["user_id"]),
    ).fetchone()
    conn.close()

    if not row:
        flash("Result not found.", "error")
        return redirect(url_for("home"))

    return render_template("result.html", result=dict(row))


# --------------------------------------------------------------------------
# MAIN
# --------------------------------------------------------------------------
if __name__ == "__main__":
    os.makedirs(os.path.join(os.path.dirname(__file__), "database"), exist_ok=True)
    init_db()
    app.run(debug=True, port=5000)
