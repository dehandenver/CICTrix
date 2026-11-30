import os
from pathlib import Path
from dotenv import load_dotenv
from pydantic_settings import BaseSettings

# Always resolve .env relative to this file, regardless of CWD at startup
_ENV_PATH = Path(__file__).resolve().parent.parent.parent / ".env"
_ROOT_ENV_PATH = Path(__file__).resolve().parent.parent.parent.parent / ".env"

if _ENV_PATH.exists():
    load_dotenv(_ENV_PATH)
if _ROOT_ENV_PATH.exists():
    load_dotenv(_ROOT_ENV_PATH)


class Settings(BaseSettings):
    """Application settings from environment variables"""

    # Supabase
    SUPABASE_URL: str = os.getenv("SUPABASE_URL") or os.getenv("VITE_SUPABASE_URL", "")
    SUPABASE_KEY: str = os.getenv("SUPABASE_KEY") or os.getenv("VITE_SUPABASE_ANON_KEY", "")
    SUPABASE_SERVICE_ROLE_KEY: str = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "")

    # JWT (legacy setting kept empty; backend verifies Supabase Auth JWTs directly)
    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRATION_HOURS: int = 24

    # Gemini (IPCR competency matching & assessment). Key is optional at import
    # time so the rest of the API boots without it; competency routes return a
    # clear 503 if it's unset when called.
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-flash-latest"

    # Queue drain shared secret (Step 6)
    QUEUE_DRAIN_SECRET: str = ""

    # SMTP (Email Configuration)
    SMTP_HOST: str = "smtp.gmail.com"
    SMTP_PORT: int = 587
    SMTP_USE_TLS: bool = True
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_FROM: str = ""
    SMTP_FROM_NAME: str = "CICTrix HRIS"

    class Config:
        env_file = str(_ROOT_ENV_PATH) if _ROOT_ENV_PATH.exists() else str(_ENV_PATH)
        env_file_encoding = "utf-8"
        case_sensitive = True
        extra = "ignore"


settings = Settings()
