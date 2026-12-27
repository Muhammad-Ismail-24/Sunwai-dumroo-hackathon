"""Shared paths, environment settings, and demo rules."""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
RUNTIME_DIR = DATA_DIR / "runtime"
DB_PATH = RUNTIME_DIR / "sunwai.db"
LLM_CACHE_PATH = DATA_DIR / "llm_cache.json"
WEB_DIR = ROOT_DIR / "sunwai" / "web"
ENV_PATH = ROOT_DIR / ".env"

load_dotenv(ENV_PATH, encoding="utf-8")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
LLM_MODE = os.getenv("LLM_MODE", "auto")

SEED = 42
MAX_RETRIES = 2

P_SAFETY = 50
P_PROPERTY = 25
P_DEADLINE = 20
DEADLINE_HOURS = 48
PEOPLE_BANDS = ((5, 5), (20, 10), (100, 15))
P_WAIT_PER_DAY = 2
P_WAIT_CAP = 20
PRIORITY_LEVELS = ((50, "urgent"), (30, "high"), (15, "normal"), (0, "low"))

HIDDEN_TEST_MAX_MINOR_ERRORS = 1
DEPARTMENTS = {
    "exam": "Examination Office",
    "schedule": "Academic Office",
    "facilities": "Maintenance",
    "fees": "Accounts",
    "it": "IT Services",
    "conduct": "Student Affairs",
    "other": "Student Affairs",
}
DANGER_WORDS = (
    "fire", "smoke", "wire", "shock", "gas", "injury", "injured",
    "harass", "threat", "collapse", "self-harm", "suicide", "assault",
    "spark", "electric", "burn", "smell", "leak", "flood", "fall", "fell",
    "broken glass", "railing", "ceiling", "trapped", "blocked exit", "fire exit",
    "attack", "hurt", "hit me", "stalk", "following me", "unsafe", "weapon",
    "bleeding", "faint", "unconscious", "poison",
)
DANGER_WORD_ENDINGS = (
    "s", "es", "d", "ed", "ing", "er", "ers", "en", "ened", "ening", "ment", "al", "ity",
)

REP_MIN = 0
REP_MAX = 100
REP_FOUNDER = 50
REP_NEWCOMER = 30
REP_TEST_PASS = 3
REP_ROUTINE_PASS = 1
REP_ROUTINE_PARTIAL_PASS = 0
REP_FAIL = -15
REP_FORGOTTEN = -5
REP_DISHONEST = -40
REP_SUSPEND_BELOW = 25
TRIALS_NEEDED = 3
TEST_REP_THRESHOLD = 60
TEST_RATE_LOW = 0.5
TEST_RATE_HIGH = 0.2

LOAD_PENALTY = 5
FAIR_CHANCE_EVERY = 4

REVIEW_NEUTRAL_STARS = 3
REVIEW_WEIGHT = 0.5
REVIEW_CAP = 10

MESSAGE_MAX_AGE = 60
NAME_LOOKALIKE_MAP = {"0": "o", "1": "l", "i": "l"}
NAME_SIMILARITY_LIMIT = 0.85

FORGOTTEN_HOURS = {"urgent": 4, "high": 24, "normal": 72, "low": 168, "unscored": 24}
