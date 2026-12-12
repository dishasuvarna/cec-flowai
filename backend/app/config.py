import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./dev.db")
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-change-me")
TOKEN_HOURS = 12

ATTENDANCE_MIN = 85.0      # per-subject minimum %
MAX_HACKATHONS_PER_SEM = 2  # max hackathons a student can attend per semester

DATA_DIR = Path(os.getenv("DATA_DIR", "data"))
LETTER_DIR = DATA_DIR / "letters"
CERT_DIR = DATA_DIR / "certificates"
BROCHURE_DIR = DATA_DIR / "brochures"
LEAVE_DIR = DATA_DIR / "leave_docs"
for d in (DATA_DIR, LETTER_DIR, CERT_DIR, BROCHURE_DIR, LEAVE_DIR):
    d.mkdir(parents=True, exist_ok=True)

# --- LLM (optional). Without a key every agent falls back to deterministic rules.
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
LLM_MODEL_FAST = os.getenv("LLM_MODEL_FAST", "claude-haiku-5-5")   # classification
LLM_MODEL = os.getenv("LLM_MODEL", "claude-sonnet-5-5")            # copilot + auditor
LLM_TIMEOUT = float(os.getenv("LLM_TIMEOUT", "20"))

# --- Connected channels (all optional; an unset channel is simply skipped)
APP_BASE_URL = os.getenv("APP_BASE_URL", "http://localhost:5173")      # frontend, used in message links
API_PUBLIC_URL = os.getenv("API_PUBLIC_URL", "http://localhost:8000")  # backend, used for calendar feed + webhooks
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "") or SMTP_USER
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_BOT_USERNAME = os.getenv("TELEGRAM_BOT_USERNAME", "")
WEBHOOK_URL = os.getenv("WEBHOOK_URL", "")            # Slack / Teams / Discord incoming-webhook URL
EVENT_FEEDS = [u.strip() for u in os.getenv("EVENT_FEEDS", "").split(",") if u.strip()]   # .ics URLs
INBOX_DIR = DATA_DIR / "inbox"
(INBOX_DIR / "attendance").mkdir(parents=True, exist_ok=True)

# --- Optional free LLM providers: anything with an OpenAI-compatible API (Groq, Gemini, OpenRouter, Ollama)
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "anthropic")      # anthropic | openai
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "").rstrip("/")
LLM_API_KEY = os.getenv("LLM_API_KEY", "")
# Reasoning models (e.g. gpt-oss on Groq) spend part of max_tokens on hidden thinking; a small cap can leave an empty
# answer, which the agents treat as "no LLM" and fall back to rules. These two optional knobs guard against that.
LLM_REASONING_EFFORT = os.getenv("LLM_REASONING_EFFORT", "")       # low | medium | high ; blank = not sent
LLM_MIN_TOKENS = int(os.getenv("LLM_MIN_TOKENS", "0"))             # floor for max_tokens on the openai provider
