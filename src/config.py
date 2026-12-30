from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent
PROMPTS_FILE = BASE_DIR / "prompts" / "criteria.md"
SYLLABUS_FILE = BASE_DIR / "prompts" / "edital_bacen.md"


@dataclass(frozen=True)
class Settings:
    telegram_bot_token: str
    telegram_allowed_user_id: int
    gemini_api_key: str
    gemini_model: str
    default_deck_name: str
    prompts_file: Path = PROMPTS_FILE
    syllabus_file: Path = SYLLABUS_FILE


def load_settings() -> Settings:
    telegram_bot_token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not telegram_bot_token:
        raise ValueError("Variável de ambiente TELEGRAM_BOT_TOKEN não definida.")

    raw_user_id = os.getenv("TELEGRAM_ALLOWED_USER_ID", "").strip()
    if not raw_user_id:
        raise ValueError("Variável de ambiente TELEGRAM_ALLOWED_USER_ID não definida.")
    try:
        allowed_user_id = int(raw_user_id)
    except ValueError as exc:
        raise ValueError(
            "TELEGRAM_ALLOWED_USER_ID deve ser um número inteiro válido."
        ) from exc

    gemini_api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not gemini_api_key:
        raise ValueError("Variável de ambiente GEMINI_API_KEY não definida.")

    gemini_model = os.getenv("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    default_deck_name = os.getenv("DEFAULT_DECK_NAME", "auto").strip() or "auto"

    return Settings(
        telegram_bot_token=telegram_bot_token,
        telegram_allowed_user_id=allowed_user_id,
        gemini_api_key=gemini_api_key,
        gemini_model=gemini_model,
        default_deck_name=default_deck_name,
    )
