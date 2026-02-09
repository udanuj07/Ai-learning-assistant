from __future__ import annotations

import random
import re
from datetime import datetime
from typing import Any, Dict, List

from flask import Blueprint, jsonify, request
from flask_login import current_user, login_required

from ..extensions import db
from ..models import InterviewScore, LearningHistory, SavedLesson

api_bp = Blueprint("api", __name__, url_prefix="/api")

MAX_TEXT_LEN = 500

LEVEL_PROFILES = {
    "beginner": {
        "tone": "Plain language with concrete analogies",
        "structure": ["What it is", "Why it matters", "Simple example"],
        "depth": "low",
    },
    "intermediate": {
        "tone": "Practical and implementation-focused",
        "structure": ["Core idea", "How it works", "Common pitfalls"],
        "depth": "medium",
    },
    "advanced": {
        "tone": "Technical and theory-driven",
        "structure": ["Formal view", "Derivation", "Tradeoffs"],
        "depth": "high",
    },
}

CODE_TEMPLATES = {
    "python": """def solve(problem):\n    # 1. Parse input\n    // 2. Apply algorithm\n    // 3. Return output\n    return None\n""",
    "javascript": """function solve(problem) {\n  // 1. Parse input\n  // 2. Apply algorithm\n  // 3. Return output\n  return null;\n}\n""",
    "java": """class Solution {\n  public static void solve(Object problem) {\n    // 1. Parse input\n    // 2. Apply algorithm\n    // 3. Return output\n  }\n}\n""",
    "c++": """#include <iostream>\nusing namespace std;\n\nvoid solve() {\n  // 1. Parse input\n  // 2. Apply algorithm\n  // 3. Return output\n}\n\nint main() {\n  solve();\n  return 0;\n}\n""",
}

STOP_WORDS = {
    "the",
    "and",
    "or",
    "of",
    "to",
    "in",
    "a",
    "an",
    "for",
    "on",
    "with",
    "is",
    "are",
    "be",
    "as",
    "by",
    "at",
    "from",
    "that",
    "this",
    "it",
    "into",
}

INTERVIEW_QUESTIONS = [
    {
        "id": "ml-01",
        "question": "Explain the bias-variance tradeoff in machine learning.",
        "keywords": ["bias", "variance", "underfitting", "overfitting"],
        "difficulty": "intermediate",
    },
    {
        "id": "ml-02",
        "question": "When would you choose precision over recall?",
        "keywords": ["precision", "recall", "false positives", "false negatives"],
        "difficulty": "beginner",
    },
    {
        "id": "ml-03",
        "question": "Describe how gradient descent updates model parameters.",
        "keywords": ["gradient", "learning rate", "loss", "update"],
        "difficulty": "beginner",
    },
    {
        "id": "ml-04",
        "question": "What is the role of regularization in model training?",
        "keywords": ["regularization", "overfitting", "penalty", "generalization"],
        "difficulty": "intermediate",
    },
    {
        "id": "ml-05",
        "question": "Compare batch, mini-batch, and stochastic gradient descent.",
        "keywords": ["batch", "mini-batch", "stochastic", "convergence"],
        "difficulty": "advanced",
    },
]


class APIError(ValueError):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


def api_error(message: str, status_code: int = 400):
    response = jsonify({"error": message, "status": status_code})
    response.status_code = status_code
    return response


def safe_json() -> Dict[str, Any]:
    if not request.is_json:
        raise APIError("Expected JSON payload.")
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise APIError("Malformed JSON payload.")
    return data


def validate_text(value: Any, field: str, min_len: int = 2) -> str:
    if not isinstance(value, str):
        raise APIError(f"{field} must be a string.")
    cleaned = value.strip()
    if len(cleaned) < min_len:
        raise APIError(f"{field} is too short.")
    if len(cleaned) > MAX_TEXT_LEN:
        raise APIError(f"{field} is too long (max {MAX_TEXT_LEN}).")
    return cleaned


def normalize(text: str) -> List[str]:
    tokens = re.findall(r"[a-zA-Z0-9]+", text.lower())
    return [token for token in tokens if token not in STOP_WORDS]


def extract_keywords(topic: str) -> List[str]:
    words = normalize(topic)
    return list(dict.fromkeys(words))[:6]


def build_explanation(topic: str, level: str) -> Dict[str, Any]:
    profile = LEVEL_PROFILES.get(level, LEVEL_PROFILES["beginner"])
    keywords = extract_keywords(topic)
    core = ", ".join(keywords) if keywords else topic

    sections = {
        "beginner": [
            f"{topic} helps you connect inputs to outputs without getting lost in details.",
            "Think of it like a recipe: gather ingredients, follow steps, and taste-check the result.",
            "A simple example can clarify the idea before diving deeper.",
        ],
        "intermediate": [
            f"{topic} focuses on reliable steps and how they impact performance.",
            "You should track assumptions, edge cases, and why each step is necessary.",
            "Pitfalls include mis-specified objectives and ignoring data distribution shifts.",
        ],
        "advanced": [
            f"{topic} can be framed formally with objective functions and constraints.",
            "Derive the method, then evaluate stability, complexity, and convergence tradeoffs.",
            f"Consider how {core} behave under scaling, noise, and distribution shift.",
        ],
    }

    explanation = " ".join(sections[level])
    key_points = [
        f"Focus terms: {core}.",
        f"Depth: {profile['depth']}.",
        f"Structure: {', '.join(profile['structure'])}.",
    ]
    comprehension_prompt = (
        "In your own words, summarize the idea and give one example."
    )

    return {
        "explanation": explanation,
        "key_points": key_points,
        "comprehension_prompt": comprehension_prompt,
    }


def build_code(prompt: str, language: str) -> str:
    template = CODE_TEMPLATES.get(language.lower())
    if template:
        return template
    return (
        "// Pseudocode\n"
        "// 1. Parse input\n"
        "// 2. Apply algorithm\n"
        "// 3. Return output\n"
    )


def confusion_check(topic: str, summary: str, level: str) -> Dict[str, Any]:
    topic_keywords = set(extract_keywords(topic))
    summary_tokens = set(normalize(summary))
    overlap = topic_keywords.intersection(summary_tokens)
    score = 0.0 if not topic_keywords else len(overlap) / len(topic_keywords)
    understood = score >= 0.4

    if understood:
        feedback = "Nice work. Your summary captured the core idea."
        simplified = None
        next_steps = "Try applying the concept to a new example."
    else:
        feedback = (
            "It looks like the key terms didn’t show up yet. Let’s simplify it."
        )
        simplified = (
            f"Simplified: {topic} is about taking a clear input, applying a repeatable step, "
            "and checking the output. Keep it to one main goal and one example."
        )
        next_steps = (
            "Rewrite your summary using one keyword and one real-world example."
        )

    return {
        "understood": understood,
        "score": round(score, 2),
        "feedback": feedback,
        "simplified_explanation": simplified,
        "next_steps": next_steps,
        "level": level,
    }


def pick_question(difficulty: str | None) -> Dict[str, Any]:
    if difficulty:
        pool = [q for q in INTERVIEW_QUESTIONS if q["difficulty"] == difficulty]
    else:
        pool = INTERVIEW_QUESTIONS
    return random.choice(pool)


def evaluate_answer(question_id: str, answer: str) -> Dict[str, Any]:
    question = next(
        (q for q in INTERVIEW_QUESTIONS if q["id"] == question_id), None
    )
    if not question:
        raise APIError("Unknown question ID.")

    keywords = question["keywords"]
    answer_tokens = set(normalize(answer))
    hits = [kw for kw in keywords if kw in answer_tokens]
    score = len(hits) / len(keywords)

    if score >= 0.75:
        feedback = "Strong answer. You covered most of the critical concepts."
    elif score >= 0.4:
        feedback = "Good start. Add more detail on missing concepts."
    else:
        feedback = "Needs more clarity. Focus on the key concepts listed below."

    return {
        "question": question["question"],
        "score": round(score, 2),
        "matched_keywords": hits,
        "missing_keywords": [kw for kw in keywords if kw not in hits],
        "feedback": feedback,
        "model_answer": (
            f"Key concepts to include: {', '.join(keywords)}."
        ),
    }


def log_history(topic: str, explanation_type: str) -> None:
    if not current_user.is_authenticated:
        return
    history = LearningHistory(
        user_id=current_user.id,
        topic=topic,
        explanation_type=explanation_type,
    )
    db.session.add(history)
    db.session.commit()


def log_score(question_id: str, score: float) -> None:
    if not current_user.is_authenticated:
        return
    record = InterviewScore(
        user_id=current_user.id,
        question_id=question_id,
        score=score,
    )
    db.session.add(record)
    db.session.commit()


@api_bp.errorhandler(APIError)
def handle_api_error(error: APIError):
    return api_error(str(error), error.status_code)


@api_bp.errorhandler(500)
def handle_500(_error):
    return api_error("Server error.", 500)


@api_bp.post("/explain")
def explain():
    data = safe_json()
    topic = validate_text(data.get("topic"), "topic")
    level = (data.get("level") or "beginner").strip().lower()
    if level not in LEVEL_PROFILES:
        raise APIError("level must be beginner, intermediate, or advanced.")

    payload = build_explanation(topic, level)
    try:
        log_history(topic, f"explain:{level}")
    except Exception:
        db.session.rollback()

    return jsonify(
        {
            "topic": topic,
            "level": level,
            "explanation": payload["explanation"],
            "key_points": payload["key_points"],
            "comprehension_prompt": payload["comprehension_prompt"],
            "generated_at": datetime.utcnow().isoformat() + "Z",
        }
    )


@api_bp.post("/confusion_check")
def confusion():
    data = safe_json()
    topic = validate_text(data.get("topic"), "topic")
    summary = validate_text(data.get("summary"), "summary", min_len=10)
    level = (data.get("level") or "beginner").strip().lower()
    if level not in LEVEL_PROFILES:
        raise APIError("level must be beginner, intermediate, or advanced.")

    result = confusion_check(topic, summary, level)
    try:
        log_history(topic, "confusion_check")
    except Exception:
        db.session.rollback()

    result["checked_at"] = datetime.utcnow().isoformat() + "Z"
    return jsonify(result)


@api_bp.post("/generate_code")
def generate_code():
    data = safe_json()
    prompt = validate_text(data.get("prompt"), "prompt")
    language = (data.get("language") or "python").strip().lower()
    if language not in CODE_TEMPLATES:
        raise APIError("Unsupported language.")

    code = build_code(prompt, language)
    try:
        log_history(prompt, f"code:{language}")
    except Exception:
        db.session.rollback()

    return jsonify(
        {
            "prompt": prompt,
            "language": language,
            "code": code,
            "generated_at": datetime.utcnow().isoformat() + "Z",
        }
    )


@api_bp.post("/bookmarks")
@login_required
def save_bookmark():
    data = safe_json()
    topic = validate_text(data.get("topic"), "topic")
    summary = validate_text(data.get("summary"), "summary", min_len=10)

    record = SavedLesson(
        user_id=current_user.id,
        topic=topic,
        summary=summary,
    )
    try:
        db.session.add(record)
        db.session.commit()
    except Exception:
        db.session.rollback()
        raise APIError("Failed to save bookmark.", 500)

    return jsonify({"status": "saved"})


@api_bp.post("/interview/question")
def interview_question():
    data = safe_json()
    difficulty = (data.get("difficulty") or "").strip().lower() or None
    if difficulty and difficulty not in LEVEL_PROFILES:
        raise APIError("difficulty must be beginner, intermediate, or advanced.")

    question = pick_question(difficulty)
    return jsonify(
        {
            "id": question["id"],
            "question": question["question"],
            "difficulty": question["difficulty"],
        }
    )


@api_bp.post("/interview/evaluate")
def interview_evaluate():
    data = safe_json()
    question_id = validate_text(data.get("question_id"), "question_id")
    answer = validate_text(data.get("answer"), "answer", min_len=8)

    result = evaluate_answer(question_id, answer)
    try:
        log_score(question_id, float(result["score"]))
    except Exception:
        db.session.rollback()

    result["evaluated_at"] = datetime.utcnow().isoformat() + "Z"
    return jsonify(result)
