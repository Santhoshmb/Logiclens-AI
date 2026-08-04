-- LogicLens AI Database Schema
-- 3 tables: Users, Questions, Results

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    question_text TEXT NOT NULL,
    question_order INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    answers_json TEXT NOT NULL,          -- all 5 answers stored as JSON
    logical_score INTEGER,
    problem_solving_score INTEGER,
    communication_score INTEGER,
    creativity_score INTEGER,
    overall_score REAL,
    feedback TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users (id)
);

-- Seed 5 logical reasoning questions
INSERT INTO questions (question_text, question_order) VALUES
('A farmer has to cross a river with a fox, a chicken, and a bag of grain. The boat can only carry the farmer and one item at a time. If left alone together, the fox will eat the chicken, and the chicken will eat the grain. How should the farmer cross the river safely? Explain your reasoning step by step.', 1),
('You have 8 identical-looking balls. One of them is slightly heavier than the rest. Using a balance scale only twice, how would you find the heavier ball? Explain your approach.', 2),
('A company''s sales dropped 30% after they increased prices by 10%. As a decision maker, how would you analyze whether the price increase was the right move, and what would you investigate next?', 3),
('You are given a sequence: 2, 6, 12, 20, 30, ? What is the next number, and what pattern or rule did you use to figure it out?', 4),
('Your team has two options: Option A is guaranteed to save $10,000 but is slow to implement. Option B could save $25,000 but has a 40% chance of failing completely. Which would you choose and why? Explain your reasoning and any assumptions you made.', 5);
