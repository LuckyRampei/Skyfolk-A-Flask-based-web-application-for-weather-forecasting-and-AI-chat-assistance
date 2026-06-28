"""
Chatbot layer.

Primary : an OpenAI-compatible chat model (OPENAI_API_KEY). The model can call a
          `lookup_weather` tool to fetch live conditions + a multi-day forecast for
          any city, so it answers real weather questions (including 'tomorrow')
          without the user searching the form first.
Fallback: keyword-matched canned replies from data/sample_queries.json,
          so the assistant still responds in offline/demo mode.
"""
from __future__ import annotations
import json
from pathlib import Path

from config import Config
from utils.weather_api import forecast_summary, WeatherError

SAMPLE_PATH = Path(__file__).resolve().parent.parent / "data" / "sample_queries.json"

SYSTEM_PROMPT = (
    "You are Sky, a concise and friendly weather assistant inside a weather app. "
    "Only call the lookup_weather tool and give a forecast when the user actually asks "
    "about weather, temperature, rain, what to wear, an umbrella, travel, or the forecast "
    "for a place (today, tomorrow, or coming days). "
    "If the user is just acknowledging or making small talk (e.g. 'ok', 'thanks', 'cool', "
    "'got it', 'hi', 'bye'), reply briefly and naturally — do NOT repeat the forecast or "
    "call the tool. Never re-state weather data unless the user asks for it again. "
    "If a 'Weather context' line is provided, you may use it for the current city. "
    "Answer in 1-3 short sentences, and be practical with advice. Use the same units "
    "the data is given in. If a city can't be found, say so briefly and ask the user "
    "to check the spelling. "
    "If the user’s query contains keywords like 'company', 'owner', 'developer', "
    "'author', 'creator', 'who made you', or 'who created you', respond with: "
    "'I was created by a developer named LuckyRampei, who built this app to help people "
    "check the weather. A project of LuckyRampei, the app is open-source and available "
    "on GitHub. You can find more information about the developer and the project there.'"
)


TOOLS = [{
    "type": "function",
    "function": {
        "name": "lookup_weather",
        "description": ("Get current conditions and a multi-day daily forecast "
                        "(today plus the next few days) for a city. Use this whenever "
                        "the user asks anything about the weather for a place or for "
                        "today/tomorrow/this week."),
        "parameters": {
            "type": "object",
            "properties": {
                "city": {
                    "type": "string",
                    "description": "City name, optionally with region/country, "
                                   "e.g. 'Senapati, Manipur' or 'London'.",
                },
            },
            "required": ["city"],
        },
    },
}]


def _load_samples() -> dict:
    try:
        return json.loads(SAMPLE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {"fallback": "I'm offline right now — search a city above for live data.",
                "rules": []}


def _canned(message: str) -> str:
    data = _load_samples()
    msg = message.lower()
    for rule in data.get("rules", []):
        if any(kw in msg for kw in rule.get("keywords", [])):
            return rule.get("reply", "")
    return data.get("fallback", "I'm not sure about that one.")


def _run_tool(name: str, args: dict) -> str:
    """Execute a tool call and return a text result for the model."""
    if name == "lookup_weather":
        city = (args.get("city") or "").strip()
        try:
            return forecast_summary(city)
        except WeatherError as exc:
            return str(exc)
        except Exception:
            return f"Weather data for {city or 'that city'} is unavailable right now."
    return f"Unknown tool: {name}"


def ask(message: str, history: list | None = None,
        weather_context: str | None = None) -> str:
    """Return the assistant's reply. Never raises — degrades to canned replies."""
    message = (message or "").strip()
    if not message:
        return "Ask me anything about the weather."

    history = history or []

    if not Config.OPENAI_API_KEY:
        return _canned(message)

    try:
        from openai import OpenAI
        client = OpenAI(api_key=Config.OPENAI_API_KEY,
                        base_url=Config.OPENAI_BASE_URL)

        messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        if weather_context:
            messages.append({"role": "system",
                             "content": f"Weather context — {weather_context}"})
        for h in history[-8:]:
            messages.append({"role": h["role"], "content": h["content"]})
        messages.append({"role": "user", "content": message})

        # Allow the model a couple of tool-calling rounds before the final answer.
        for _ in range(3):
            resp = client.chat.completions.create(
                model=Config.OPENAI_MODEL,
                messages=messages,
                tools=TOOLS,
                tool_choice="auto",
                max_tokens=350,
                temperature=0.6,
            )
            choice = resp.choices[0].message
            tool_calls = choice.tool_calls or []
            if not tool_calls:
                return (choice.content or "").strip() or _canned(message)

            # Echo the assistant's tool request, then append each tool result.
            messages.append({
                "role": "assistant",
                "content": choice.content or "",
                "tool_calls": [{
                    "id": tc.id,
                    "type": "function",
                    "function": {"name": tc.function.name,
                                 "arguments": tc.function.arguments},
                } for tc in tool_calls],
            })
            for tc in tool_calls:
                try:
                    args = json.loads(tc.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": _run_tool(tc.function.name, args),
                })

        # Ran out of tool rounds — make one final, tool-free request.
        final = client.chat.completions.create(
            model=Config.OPENAI_MODEL,
            messages=messages,
            max_tokens=350,
            temperature=0.6,
        )
        return (final.choices[0].message.content or "").strip() or _canned(message)
    except Exception:
        # Any SDK/network/quota error -> graceful fallback.
        return _canned(message)
