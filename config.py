"""
Central configuration.

Secrets are read from environment variables — never hardcode keys in source.
For local dev, drop them in a `.env` file (see .env.example); python-dotenv loads it.
"""
import os
from pathlib import Path

# Optional: load a local .env so you don't have to export vars every shell.
try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).resolve().parent / ".env")
except Exception:
    pass


class Config:
    # --- Flask ---
    # Used to sign the session cookie. Set a long random value in production.
    SECRET_KEY = os.getenv("FLASK_SECRET_KEY", "dev-only-change-me")

    # --- Weather provider ---
    # OpenWeatherMap key (https://openweathermap.org/api).
    # If empty, the app transparently falls back to keyless Open-Meteo,
    # so it runs out of the box with zero setup.
    OPENWEATHER_API_KEY = os.getenv("OPENWEATHER_API_KEY", "")

    # --- Chatbot provider ---
    # OpenAI key (https://platform.openai.com).
    # If empty, the chatbot falls back to canned replies from data/sample_queries.json.
    OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
    OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
    # Optional: point at any OpenAI-compatible endpoint (Groq, Gemini, etc.).
    # Empty -> the official OpenAI API.
    OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "") or None

    # --- Behaviour ---
    UNITS = os.getenv("WEATHER_UNITS", "metric")      # 'metric' (°C) or 'imperial' (°F)
    REQUEST_TIMEOUT = int(os.getenv("REQUEST_TIMEOUT", "8"))  # seconds for outbound HTTP
    MAX_CHAT_HISTORY = int(os.getenv("MAX_CHAT_HISTORY", "12"))  # messages kept in session
