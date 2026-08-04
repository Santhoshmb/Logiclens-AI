# LogicLens AI

**An AI-powered platform that evaluates *how* a candidate thinks — not just whether their final answer is correct.**

Most tools check if an answer is right or wrong. LogicLens AI analyzes the candidate's full reasoning process — logical thinking, problem-solving approach, communication clarity, and creativity — using the Gemini API, and returns detailed, human-style feedback instead of a simple correct/incorrect verdict.

---

## Features

- 🔐 Simple registration & login (password hashing, session-based auth)
- 🏠 Clean landing page explaining the platform
- 📝 5 logical reasoning questions, shown one at a time
- ⏱️ 10-minute timer with auto-submit when time runs out
- ⬅️➡️ Previous / Next navigation with progress bar
- 🤖 AI evaluation across 4 dimensions: Logical Thinking, Problem Solving, Communication, Creativity
- 📊 Results page with score breakdown, radar chart (Chart.js), and written AI feedback
- 🎨 Modern glassmorphism UI, fully responsive

---

## Tech Stack

| Layer      | Technology              |
|------------|--------------------------|
| Backend    | Python, Flask            |
| Frontend   | HTML5, CSS3, JavaScript  |
| Database   | SQLite                   |
| AI         | Gemini API                |
| Charts     | Chart.js                  |

---

## Project Structure

```
LogicLensAI/
├── app.py                  # Main Flask application (routes, auth, AI logic)
├── requirements.txt
├── README.md
├── database/
│   ├── schema.sql          # Table definitions + seeded questions
│   └── logiclens.db        # Auto-created on first run
├── templates/
│   ├── login.html
│   ├── register.html
│   ├── home.html
│   ├── assessment.html
│   └── result.html
└── static/
    ├── css/style.css
    └── js/script.js
```

---

## Database Schema (3 tables)

- **users** — id, name, email, password_hash, created_at
- **questions** — id, question_text, question_order
- **results** — id, user_id, answers_json, logical_score, problem_solving_score, communication_score, creativity_score, overall_score, feedback, created_at

Full definitions in `database/schema.sql`.

---

## Setup & Run

1. **Clone / download the project, then install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

2. **Set your Gemini API key** (get one free at [aistudio.google.com](https://aistudio.google.com/app/apikey)):
   ```bash
   export GEMINI_API_KEY="your_key_here"      # Mac/Linux
   set GEMINI_API_KEY=your_key_here           # Windows (cmd)
   ```
   > If you skip this step, the app still runs fully — it just returns placeholder scores instead of real AI evaluation, so you can demo the flow without a key.

3. **Run the app:**
   ```bash
   python app.py
   ```
   The database and 5 seeded questions are created automatically on first run.

4. **Open in browser:**
   ```
   http://127.0.0.1:5000
   ```

---

## How It Works

1. User registers / logs in.
2. From the home page, they click **Start Assessment**.
3. They answer 5 reasoning questions (logic puzzles, decision-making scenarios, pattern recognition) within a 10-minute window.
4. On submit, all Q&A pairs are sent to the Gemini API with a prompt instructing it to score the *reasoning process*, not just correctness.
5. Scores + written feedback are saved to SQLite and shown on the results page with a radar chart.

---

## Planned Roadmap (Future Scope)

These were intentionally left out of this MVP to keep it focused, but are natural next steps:

- Recruiter / Interviewer dashboard with candidate comparison & ranking
- Admin panel for managing questions and users
- PDF / Excel export of reports
- Leaderboards and achievement badges
- Resume upload & AI resume analysis
- Mock interview mode with voice answers
- OTP-based password reset

---

## Author

Built by Santhosh as a portfolio project demonstrating full-stack development (Flask + SQLite), AI API integration, and modern responsive UI design.
