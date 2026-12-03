import os
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[3]
load_dotenv(PROJECT_ROOT / ".env")

DATABASE_URL = os.getenv("DATABASE_URL", "").strip() or "sqlite:///./campuspulse.db"
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "").strip()
WHATSAPP_API_TOKEN = os.getenv("WHATSAPP_API_TOKEN", "").strip()
WHATSAPP_PHONE_NUMBER_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "").strip()
WHATSAPP_GRAPH_API_VERSION = os.getenv("WHATSAPP_GRAPH_API_VERSION", "v22.0").strip()
APP_ENV = os.getenv("APP_ENV", "development").strip().lower()
SECRET_KEY = os.getenv("SECRET_KEY", "campuspulse-local-development-key-change-me")
ACCESS_TOKEN_MINUTES = int(os.getenv("ACCESS_TOKEN_MINUTES", "60"))

if ACCESS_TOKEN_MINUTES < 1:
    raise ValueError("ACCESS_TOKEN_MINUTES must be a positive integer")

if APP_ENV == "production" and SECRET_KEY == "campuspulse-local-development-key-change-me":
    raise ValueError("Set a strong SECRET_KEY before running in production")
