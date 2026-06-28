"""
Unit tests for routes + integration layers.

We monkeypatch the external providers so tests are fast and offline:
no real OpenWeatherMap / OpenAI calls are made.

Run:  pytest -q
"""
import json
import pytest

import app as app_module
from utils import weather_api, chat_api


# --------------------------- fixtures ---------------------------------------
@pytest.fixture
def client():
    flask_app = app_module.create_app()
    flask_app.config.update(TESTING=True, SECRET_KEY="test")
    with flask_app.test_client() as c:
        yield c


def _fake_weather():
    return {
        "city": "Testville, XX",
        "units": "°C",
        "current": {"temp": 3, "condition": "Clear", "desc": "Mostly Sunny",
                    "humidity": 45, "wind": "N 5 mph", "icon": "sun",
                    "icon_svg": "<svg></svg>"},
        "bands": [
            {"key": "morning", "label": "Morning", "temp": -1, "condition": "Clear",
             "icon": "sun", "icon_svg": "<svg></svg>", "active": False},
            {"key": "day", "label": "Day", "temp": 3, "condition": "Clear",
             "desc": "Mostly Sunny", "wind": "N 5 mph", "humidity": 45,
             "icon": "day-cloudy", "icon_svg": "<svg></svg>", "active": True},
            {"key": "evening", "label": "Evening", "temp": 0, "condition": "Clear",
             "icon": "sun", "icon_svg": "<svg></svg>", "active": False},
            {"key": "night", "label": "Night", "temp": -2, "condition": "Clear",
             "icon": "moon", "icon_svg": "<svg></svg>", "active": False},
        ],
        "source": "FakeProvider",
    }


# --------------------------- route tests ------------------------------------
def test_index_ok(client):
    resp = client.get("/")
    assert resp.status_code == 200
    assert b"Sky" in resp.data


def test_weather_renders_bands(client, monkeypatch):
    monkeypatch.setattr(app_module, "get_weather", lambda city: _fake_weather())
    resp = client.post("/weather", data={"city": "Testville"})
    assert resp.status_code == 200
    body = resp.data.decode()
    assert "Testville" in body
    assert "Morning" in body and "Night" in body
    assert "Mostly Sunny" in body


def test_weather_empty_city_shows_error(client):
    resp = client.post("/weather", data={"city": "  "})
    assert resp.status_code == 200
    assert b"Type a city" in resp.data


def test_weather_unknown_city_handled(client, monkeypatch):
    def boom(city):
        raise weather_api.WeatherError("Couldn't find that city.")
    monkeypatch.setattr(app_module, "get_weather", boom)
    resp = client.post("/weather", data={"city": "Zzzz"})
    assert resp.status_code == 200
    assert b"Couldn&#39;t find that city." in resp.data or b"Couldn't find" in resp.data


def test_chat_returns_reply(client, monkeypatch):
    monkeypatch.setattr(app_module, "chat_ask",
                        lambda msg, hist, ctx: "Take an umbrella.")
    resp = client.post("/chat", json={"message": "rain today?"})
    assert resp.status_code == 200
    assert resp.get_json()["reply"] == "Take an umbrella."


def test_chat_empty_message_rejected(client):
    resp = client.post("/chat", json={"message": ""})
    assert resp.status_code == 400


def test_chat_reset(client):
    client.post("/chat", json={"message": "hi"})
    resp = client.post("/chat/reset")
    assert resp.get_json()["ok"] is True


def test_api_weather_json(client, monkeypatch):
    monkeypatch.setattr(app_module, "get_weather", lambda city: _fake_weather())
    resp = client.get("/api/weather?city=Testville")
    assert resp.status_code == 200
    assert resp.get_json()["city"] == "Testville, XX"


# --------------------------- layer tests ------------------------------------
def test_canned_chat_fallback(monkeypatch):
    # No OpenAI key -> canned reply path.
    monkeypatch.setattr(chat_api.Config, "OPENAI_API_KEY", "")
    reply = chat_api.ask("Will I need an umbrella?")
    assert isinstance(reply, str) and len(reply) > 0


def test_compass_direction():
    assert weather_api._compass(0) == "N"
    assert weather_api._compass(90) == "E"
    assert weather_api._compass(180) == "S"
    assert weather_api._compass(270) == "W"


def test_wmo_mapping():
    assert weather_api._wmo_to_condition(0) == "Clear"
    assert weather_api._wmo_to_condition(3) == "Cloudy"
    assert weather_api._wmo_to_condition(61) == "Rain"
    assert weather_api._wmo_to_condition(71) == "Snow"
    assert weather_api._wmo_to_condition(95) == "Thunderstorm"
