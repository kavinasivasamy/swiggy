"""Application configuration for CampusCircle."""

import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


class Config:
    """Default application configuration."""

    SECRET_KEY = os.environ.get("FLASK_SECRET_KEY") or "campuscircle-dev-secret-key-change-me"
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL") or f"sqlite:///{BASE_DIR / 'campuscircle.db'}"
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    WTF_CSRF_ENABLED = True
    WTF_CSRF_TIME_LIMIT = 3600

    # AI Assistant (optional Gemini API key; never exposed to client)
    GEMINI_API_KEY = os.environ.get("GEMINI_API_KEY", "").strip()
    GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip()

    # Official Swiggy Food MCP integration (optional; disabled unless explicitly configured)
    SWIGGY_MCP_ENDPOINT = os.environ.get("SWIGGY_MCP_ENDPOINT", "").strip()
    SWIGGY_MCP_API_KEY = os.environ.get("SWIGGY_MCP_API_KEY", "").strip()

    # Default billing settings for group orders
    DEFAULT_TAX_RATE_PERCENT = 5.0
    DEFAULT_DELIVERY_FEE = 40.0


class TestConfig(Config):
    """Configuration for automated tests."""

    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    WTF_CSRF_ENABLED = True
    GEMINI_API_KEY = ""
    SWIGGY_MCP_ENDPOINT = ""
    SWIGGY_MCP_API_KEY = ""
