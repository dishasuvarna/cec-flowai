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
for d in (DATA_DIR, LETTER_DIR, CERT_DIR, BROCHURE_DIR):
    d.mkdir(parents=True, exist_ok=True)
