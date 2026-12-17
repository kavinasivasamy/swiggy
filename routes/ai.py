"""Campus Food AI assistant routes."""

from flask import Blueprint, current_app, jsonify, render_template, request
from routes import login_required
from services.ai_assistant import ask_campus_food_ai

ai_bp = Blueprint("ai", __name__, url_prefix="/ai")


@ai_bp.route("/")
@login_required
def chat_page():
    gemini_enabled = bool(current_app.config.get("GEMINI_API_KEY", "").strip())
    sample_prompts = [
        "Suggest a meal under ₹150",
        "Find affordable vegetarian food",
        "Suggest a restaurant for five friends",
        "Which restaurant has budget-friendly food?",
        "Recommend food based on group preferences",
    ]
    return render_template(
        "ai/chat.html",
        gemini_enabled=gemini_enabled,
        sample_prompts=sample_prompts,
    )


@ai_bp.route("/ask", methods=["POST"])
@login_required
def ask():
    data = request.get_json(silent=True) or {}
    question = (data.get("question") or request.form.get("question") or "").strip()
    if not question:
        return jsonify({"error": "Please enter a question for Campus Food AI."}), 400
    if len(question) > 400:
        return jsonify({"error": "Question is too long (max 400 characters)."}), 400

    result = ask_campus_food_ai(question)
    return jsonify(result)
