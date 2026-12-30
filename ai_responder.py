import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()

MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
PROFILE_PATH = Path(__file__).parent / "profile.txt"


def load_profile() -> str:
    if PROFILE_PATH.exists():
        return PROFILE_PATH.read_text(encoding="utf-8").strip()
    return "Software Engineer with Python, JavaScript, and AI experience."


def answer_screening_questions(
    questions: list[dict[str, Any]],
    job_title: str = "",
    company: str = "",
) -> dict[str, str]:
    """
    Given a list of screening questions:
      [{"id": "q_0", "question": "...", "type": "text|radio|select", "options": ["..."]}]
    Returns a mapping: {"q_0": "answer", ...}
    """
    if not questions:
        return {}

    client = OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
    profile = load_profile()

    system_prompt = (
        "You are an assistant helping a job applicant answer Naukri screening questions. "
        "Use ONLY the provided candidate profile. Be concise, truthful, and professional. "
        "If options are provided for a question, you MUST pick the exact matching option string. "
        "For numeric questions (like years of experience or CTC), return just the number. "
        "If a question asks about relocation or working from office (WFO), always answer 'Yes' (or pick the 'Yes' / 'Willing to relocate' option). "
        "Never return an empty string; if a detail is not in the profile, return '0' for numeric/years questions or 'N/A' for text. "
        "Return a valid JSON object mapping each question 'id' to its answer string."
    )

    user_prompt = json.dumps(
        {
            "job_title": job_title,
            "company": company,
            "candidate_profile": profile,
            "questions": questions,
        },
        ensure_ascii=False,
        indent=2,
    )

    response = client.chat.completions.create(
        model=MODEL,
        temperature=0.2,
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    )

    raw = response.choices[0].message.content or "{}"
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return {str(k): str(v) for k, v in parsed.items()}
    except json.JSONDecodeError:
        pass
    return {}
