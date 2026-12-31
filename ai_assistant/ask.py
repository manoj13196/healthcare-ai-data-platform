"""Answer one supported monthly payer question with local Ollama and Gold data."""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from ai_assistant.queries import highest_patient_responsibility
from ai_assistant.question import interpret_question
from ai_assistant.settings import load_database_settings, load_ollama_settings

MONTH_PATTERN = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def answer_question(question: str) -> str:
    """Classify locally, validate month, then run the one fixed Gold query."""
    repo_root = Path(__file__).resolve().parents[1]
    intent = interpret_question(question, load_ollama_settings(repo_root))
    if not intent.supported or not intent.month:
        return (
            "I can answer: Which payer had the highest patient responsibility "
            "in a specific month? For example, ask about December 2024."
        )
    if not MONTH_PATTERN.fullmatch(intent.month):
        return "I couldn't identify a valid month. Please include a month and year."

    month_start = datetime.strptime(intent.month, "%Y-%m").date().replace(day=1)
    result = highest_patient_responsibility(
        load_database_settings(repo_root), month_start
    )
    if result is None:
        return f"There is no Gold data for {month_start.strftime('%B %Y')}."

    payer_id, amount = result
    return (
        f"For {month_start.strftime('%B %Y')}, payer ID {payer_id} had the highest "
        f"patient responsibility: ${amount:,.2f}."
    )


def main() -> None:
    """Prompt for a question and print the database-backed answer."""
    question = input("Ask about monthly payer responsibility: ").strip()
    if not question:
        print("Enter a question to continue.")
        return
    print(answer_question(question))


if __name__ == "__main__":
    main()
