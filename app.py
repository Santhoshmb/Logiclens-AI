"""
LogicLens AI - Main Flask Application
--------------------------------------
A platform that evaluates HOW a candidate thinks (logic, reasoning,
problem solving, creativity) rather than just checking a final answer.

Run with: python app.py
"""

import os
import json
import time
import random
import sqlite3
from functools import wraps
from flask import Flask, render_template, request, redirect, url_for, session, flash, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from database.question_bank import QUESTION_BANK

# Each attempt shows this many questions, chosen at random from QUESTION_BANK.
QUESTIONS_PER_ATTEMPT = 5

# Load GEMINI_API_KEY from a .env file in the project folder when present.
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))
except ImportError:
    pass

# Current Gemini SDK. The old google-generativeai package and gemini-1.5-flash
# model are retired, so scoring goes through google-genai instead.
import sys

GENAI_IMPORT_ERROR = ""
try:
    from google import genai
    GENAI_AVAILABLE = True
except Exception as _e:  # not just ImportError: broken dependencies raise other errors
    GENAI_AVAILABLE = False
    GENAI_IMPORT_ERROR = f"{type(_e).__name__}: {_e}"
    print(f"[LogicLens] Could not import google-genai -> {GENAI_IMPORT_ERROR}")
    print(f"[LogicLens] Python being used: {sys.executable}")

# --------------------------------------------------------------------------
# APP CONFIG
# --------------------------------------------------------------------------
app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret-key-change-this")

DB_PATH = os.path.join(os.path.dirname(__file__), "database", "logiclens.db")
SCHEMA_PATH = os.path.join(os.path.dirname(__file__), "database", "schema.sql")

# Put your key in a .env file: GEMINI_API_KEY=your_key_here
# Get a free key at https://aistudio.google.com/app/apikey
GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash").strip()

# Backup models used automatically if the main one is overloaded.
# Change them with GEMINI_FALLBACK_MODELS in .env (comma separated) if needed.
FALLBACK_MODELS = [
    m.strip()
    for m in os.environ.get("GEMINI_FALLBACK_MODELS", "gemini-2.5-flash,gemini-2.5-flash-lite").split(",")
    if m.strip()
]
MODEL_CHAIN = [GEMINI_MODEL] + [m for m in FALLBACK_MODELS if m != GEMINI_MODEL]
RETRIES_PER_MODEL = 2

# Set to True only when USE_AI=1 is in .env. Default is the built-in scorer.
USE_AI = os.environ.get("USE_AI", "0").strip() == "1"

EVAL_SCHEMA = {
    "type": "object",
    "properties": {
        "logical_score": {"type": "integer", "minimum": 1, "maximum": 10},
        "problem_solving_score": {"type": "integer", "minimum": 1, "maximum": 10},
        "communication_score": {"type": "integer", "minimum": 1, "maximum": 10},
        "creativity_score": {"type": "integer", "minimum": 1, "maximum": 10},
        "feedback": {"type": "string"},
    },
    "required": [
        "logical_score",
        "problem_solving_score",
        "communication_score",
        "creativity_score",
        "feedback",
    ],
}


# --------------------------------------------------------------------------
# DATABASE HELPERS
# --------------------------------------------------------------------------
def get_db():
    """Open a new database connection with row access by column name."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def seed_questions(conn):
    """Add any bank questions that are not already stored. Existing rows stay put."""
    existing = {
        row["question_text"]
        for row in conn.execute("SELECT question_text FROM questions")
    }
    next_order = conn.execute(
        "SELECT COALESCE(MAX(question_order), 0) FROM questions"
    ).fetchone()[0]
    for text in QUESTION_BANK:
        if text in existing:
            continue
        next_order += 1
        conn.execute(
            "INSERT INTO questions (question_text, question_order) VALUES (?, ?)",
            (text, next_order),
        )
    conn.commit()


def init_db():
    """Create tables when needed, then make sure the question bank is loaded."""
    is_new = not os.path.exists(DB_PATH)
    conn = get_db()
    if is_new:
        with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
            conn.executescript(f.read())
        conn.commit()
    seed_questions(conn)
    conn.close()


def load_attempt_questions(conn, question_ids):
    """Return questions in the same order they were shown for this attempt."""
    if not question_ids:
        return []
    placeholders = ",".join("?" for _ in question_ids)
    rows = conn.execute(
        f"SELECT id, question_text, question_order FROM questions WHERE id IN ({placeholders})",
        question_ids,
    ).fetchall()
    by_id = {row["id"]: dict(row) for row in rows}
    return [by_id[qid] for qid in question_ids if qid in by_id]


def choose_attempt_questions(conn):
    """Pick a fresh random set for a new attempt."""
    rows = conn.execute(
        "SELECT id, question_text, question_order FROM questions"
    ).fetchall()
    pool = [dict(row) for row in rows]
    count = min(QUESTIONS_PER_ATTEMPT, len(pool))
    return random.sample(pool, count)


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
def local_evaluation(qa_pairs):
    """
    Offline backup scorer. Used only when Gemini cannot answer, so the app
    always gives a result. It estimates quality from answer length, step-by-step
    wording, reasoning words and clarity. It is simpler than the real AI.
    """
    import re

    reason_words = {"because", "therefore", "since", "thus", "hence", "so", "if", "otherwise", "which"}
    step_words = {"first", "second", "third", "next", "then", "finally", "step", "after", "before", "initially"}
    option_words = {"alternatively", "another", "option", "instead", "either", "compare", "however", "but", "tradeoff"}
    creative_words = {"imagine", "unique", "novel", "creative", "idea", "design", "innovative", "analogy", "example", "suppose"}

    totals = [0.0, 0.0, 0.0, 0.0]
    for pair in qa_pairs:
        text = (pair.get("answer") or "").lower()
        if text.startswith("(no answer"):
            for i in range(4):
                totals[i] += 1
            continue
        words = re.findall(r"[a-z']+", text)
        count = len(words)
        sentences = len([s for s in re.split(r"[.!?\n]+", text) if s.strip()])
        reason_hits = sum(w in reason_words for w in words)
        step_hits = sum(w in step_words for w in words)
        option_hits = sum(w in option_words for w in words)
        creative_hits = sum(w in creative_words for w in words)

        logic = 2 + min(count / 25, 3) + min(reason_hits, 4)
        problem = 2 + min(count / 25, 3) + min(step_hits + option_hits, 4)
        comm = 2 + min(count / 20, 4) + (2 if sentences >= 2 else 0) + (1 if sentences >= 4 else 0)
        creative = 2 + min(creative_hits * 1.5, 4) + min(count / 40, 2) + min(option_hits, 1)

        for i, value in enumerate((logic, problem, comm, creative)):
            totals[i] += clamp_score(round(value))

    n = max(len(qa_pairs), 1)
    logical, problem, comm, creativity = (clamp_score(round(t / n)) for t in totals)

    names = {
        "logical thinking": logical,
        "problem solving": problem,
        "communication": comm,
        "creativity": creativity,
    }
    best = max(names, key=names.get)
    weakest = min(names, key=names.get)
    feedback = (
        "This result comes from the built-in scorer, which estimates quality from "
        "answer length, step-by-step wording, reasoning words and clarity. "
        f"Your strongest area looks like {best}. To improve {weakest}, "
        "explain each step of your thinking, give the reason behind your choices, "
        "and mention at least one alternative approach."
    )
    return {
        "logical_score": logical,
        "problem_solving_score": problem,
        "communication_score": comm,
        "creativity_score": creativity,
        "overall_score": round((logical + problem + comm + creativity) / 4, 1),
        "feedback": feedback,
    }


def evaluate_with_ai(qa_pairs):
    """
    Send all question-answer pairs to Gemini and get structured scores
    across 4 dimensions plus written feedback.

    qa_pairs: list of dicts [{"question": ..., "answer": ...}, ...]
    Returns: dict with scores + feedback, or {"error": "..."} when scoring
    cannot run. Missing keys no longer save a fake 7/10.
    """
    # Online AI is OFF by default, so there is never a 503 or a busy error.
    # To turn Gemini back on later, add USE_AI=1 to your .env file.
    if not USE_AI:
        return local_evaluation(qa_pairs)

    if not GENAI_AVAILABLE:
        return {
            "error": (
                "The Gemini package could not be loaded "
                f"({GENAI_IMPORT_ERROR}). "
                "In the SAME terminal you use to start the app, run: "
                f'"{sys.executable}" -m pip install -r requirements.txt '
                "then restart the app."
            )
        }
    if not GEMINI_API_KEY:
        return {
            "error": (
                "Real AI scoring needs a Gemini API key. Create a file named "
                ".env in the project folder with one line: "
                "GEMINI_API_KEY=your_key_here"
            )
        }

    prompt = build_evaluation_prompt(qa_pairs)

    # 20 second limit per request (value is in milliseconds), so a stuck
    # model never leaves the page spinning forever.
    client = genai.Client(api_key=GEMINI_API_KEY, http_options={"timeout": 20000})
    last_error = None

    # Try the main model first, then the fallbacks. Each model gets a few
    # retries when Google says it is busy (503 / overloaded / rate limit).
    for model_name in MODEL_CHAIN:
        for attempt in range(RETRIES_PER_MODEL):
            try:
                response = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config={
                        "response_mime_type": "application/json",
                        "response_json_schema": EVAL_SCHEMA,
                        "temperature": 0.4,
                        "max_output_tokens": 8192,
                    },
                )
                return parse_ai_response(response.text or "")
            except Exception as e:
                last_error = e
                msg = str(e)
                print(f"[LogicLens] {model_name} attempt {attempt + 1} failed: {msg[:200]}")
                busy = any(k in msg for k in ("503", "UNAVAILABLE", "429", "overloaded", "high demand"))
                if busy and attempt < RETRIES_PER_MODEL - 1:
                    time.sleep(2 * (2 ** attempt))  # wait 2s, then 4s
                    continue
                break  # timeout, other error, or retries used up: try next model

    print(f"[LogicLens] AI evaluation failed on all models: {last_error}")
    # All AI models failed: use the offline scorer so the user still gets a result.
    return local_evaluation(qa_pairs)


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


def clamp_score(value):
    """Keep a model score inside the 1-10 range the results page expects."""
    try:
        score = int(value)
    except (TypeError, ValueError):
        return 1
    return max(1, min(10, score))


def parse_ai_response(raw_text):
    """Parse the AI's JSON response. A bad payload is an error, not a fake score."""
    try:
        cleaned = raw_text.strip().replace("```json", "").replace("```", "").strip()
        data = json.loads(cleaned)

        logical = clamp_score(data.get("logical_score"))
        problem = clamp_score(data.get("problem_solving_score"))
        comm = clamp_score(data.get("communication_score"))
        creativity = clamp_score(data.get("creativity_score"))
        feedback = str(data.get("feedback", "")).strip()
        if not feedback:
            return {"error": "The AI response did not include feedback. Please try again."}

        return {
            "logical_score": logical,
            "problem_solving_score": problem,
            "communication_score": comm,
            "creativity_score": creativity,
            "overall_score": round((logical + problem + comm + creativity) / 4, 1),
            "feedback": feedback,
        }
    except Exception:
        return {"error": "Could not parse the AI response. Please try again."}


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
    """Show 5 random questions. A new Start Assessment draws a new set."""
    conn = get_db()
    fresh = request.args.get("fresh") == "1"
    question_ids = session.get("attempt_question_ids")

    if fresh or not question_ids:
        chosen = choose_attempt_questions(conn)
        question_ids = [q["id"] for q in chosen]
        session["attempt_question_ids"] = question_ids
        questions_list = chosen
    else:
        questions_list = load_attempt_questions(conn, question_ids)
        if len(questions_list) != len(question_ids):
            chosen = choose_attempt_questions(conn)
            question_ids = [q["id"] for q in chosen]
            session["attempt_question_ids"] = question_ids
            questions_list = chosen
    conn.close()

    if fresh:
        return redirect(url_for("assessment"))
    return render_template("assessment.html", questions=questions_list)


@app.route("/submit_assessment", methods=["POST"])
@login_required
def submit_assessment():
    """Score the questions from this attempt, not the whole bank."""
    data = request.get_json()
    answers = data.get("answers", {})  # { "1": "answer text", "2": "...", ... }
    question_ids = session.get("attempt_question_ids")
    if not question_ids:
        return jsonify({
            "success": False,
            "error": "This attempt has expired. Go back home and start the assessment again.",
        }), 400

    conn = get_db()
    questions = load_attempt_questions(conn, question_ids)

    qa_pairs = []
    for q in questions:
        qa_pairs.append({
            "question": q["question_text"],
            "answer": answers.get(str(q["id"]), "").strip() or "(no answer provided)",
        })

    evaluation = evaluate_with_ai(qa_pairs)
    if evaluation.get("error"):
        return jsonify({"success": False, "error": evaluation["error"]}), 502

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
    session.pop("attempt_question_ids", None)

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
os.makedirs(os.path.join(os.path.dirname(__file__), "database"), exist_ok=True)
init_db()

if __name__ == "__main__":
    app.run(debug=True, port=5000, use_reloader=False)