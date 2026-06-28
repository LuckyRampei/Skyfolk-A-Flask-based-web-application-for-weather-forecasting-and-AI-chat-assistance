# 🌤️ Skyfolk — Weather Forecast + AI Chatbot

A Flask weather app where the day is split into four full-screen **time-of-day bands**
— **Morning · Day · Evening · Night** — that *expand* on **hover, scroll, or tap** to
reveal the icon, condition, wind, and humidity. Each band carries its own **hourly
breakdown**, a multi-day **daily forecast** runs along the bottom, and **"Sky"** — an
AI assistant — answers natural-language weather questions for any city.

<p align="left">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white">
  <img alt="Flask" src="https://img.shields.io/badge/Flask-3.x-000000?logo=flask&logoColor=white">
  <img alt="License" src="https://img.shields.io/badge/License-MIT-green">
</p>

> **Runs with zero setup — no API keys required.** It falls back to keyless
> **Open-Meteo** for weather and canned replies for chat. Add keys to unlock
> **OpenWeatherMap** and a **live AI chatbot** (OpenAI, or free Groq / Gemini).

---

## ✨ Features

- **Push-pull bands** — the four time-of-day bands animate open on hover / scroll / tap.
- **Weather-mood colours** — a palette of moods (☀️ Sunny, 🌤️ Mostly sunny, ☁️ Cloudy,
  🌧️ Rain, ❄️ Snow, ⛈️ Storm, 🌫️ Fog, 🌙 Clear night) colours the hourly cells, with a
  legend in the side panel. Each band header/icon reflects that period's dominant condition.
- **Hourly forecast** — each band shows its own hours (Morning = 06–11, Day = 12–17, …),
  bucketed by timestamp.
- **8-day daily forecast** — a scrollable strip (Today → next 7 days) with highs/lows.
- **"Sky" AI chatbot** — uses **tool calling** to fetch live weather for any city it's
  asked about, including *today / tomorrow / this week* — no need to search first.
- **Graceful degradation** — every external dependency has a fallback, so the app always
  responds:
  - Weather: OpenWeatherMap → **keyless Open-Meteo**
  - Chat: OpenAI-compatible model → **canned replies** (`data/sample_queries.json`)

---

## 🚀 Quick start

```bash
git clone https://github.com/<your-username>/skyfolk.git
cd skyfolk

python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate

pip install -r requirements.txt

cp .env.example .env                 # optional — add keys to unlock live data
python app.py                        # http://127.0.0.1:5000
```

That's it — open <http://127.0.0.1:5000>, search a city, and click the chat bubble to talk to Sky.

---

## ⚙️ Configuration

All config is environment-driven (loaded from `.env` via `python-dotenv`). Everything is
optional — leave it blank and the app uses keyless/offline fallbacks.

| Variable             | Default        | Purpose                                                        |
|----------------------|----------------|----------------------------------------------------------------|
| `FLASK_SECRET_KEY`   | dev placeholder| Signs the session cookie. Set a long random value in prod.     |
| `OPENWEATHER_API_KEY`| *(empty)*      | OpenWeatherMap key. Empty → keyless **Open-Meteo**.            |
| `OPENAI_API_KEY`     | *(empty)*      | Chat model key. Empty → canned replies.                        |
| `OPENAI_BASE_URL`    | *(empty)*      | Point at any OpenAI-compatible endpoint (Groq, Gemini, …).      |
| `OPENAI_MODEL`       | `gpt-4o-mini`  | Chat model name.                                               |
| `WEATHER_UNITS`      | `metric`       | `metric` (°C) or `imperial` (°F).                              |
| `REQUEST_TIMEOUT`    | `8`            | Seconds for outbound HTTP.                                     |
| `MAX_CHAT_HISTORY`   | `12`           | Messages kept in the session.                                 |

### Free AI chatbot (no card required)

The chatbot speaks the **OpenAI-compatible** API, so any provider works. The easiest free
option is **[Groq](https://console.groq.com/keys)**:

```dotenv
OPENAI_API_KEY=gsk_your_groq_key
OPENAI_BASE_URL=https://api.groq.com/openai/v1
OPENAI_MODEL=llama-3.3-70b-versatile
```

Google **Gemini** also works via its OpenAI-compatible endpoint
(`https://generativelanguage.googleapis.com/v1beta/openai/`). See `.env.example` for blocks
you can uncomment.

> ⚠️ **Never commit real keys.** Put them in `.env` (git-ignored), not `.env.example`.

---

## 🧠 How it works

- **Bands from a real forecast** — a forecast isn't pre-split into "Morning/Evening", so
  [`utils/weather_api.py`](utils/weather_api.py) samples the hourly forecast and buckets
  each hour into its time-of-day band. The **Day** band is active by default and shows the
  full current details.
- **Mood detection** — each band/hour's condition maps to a "mood" used for colour and icon;
  precipitation is surfaced when it covers a meaningful share of a band's hours.
- **Tool-calling chatbot** — [`utils/chat_api.py`](utils/chat_api.py) gives the model a
  `lookup_weather` tool. When you ask about a place (now, tomorrow, this week), the model
  calls it, gets live data from Open-Meteo, and answers from that.

---

## 🗂️ Project layout

```
skyfolk/
├── app.py                  # routes + session chat history (app factory)
├── config.py               # env-driven config (secrets never hardcoded)
├── requirements.txt
├── templates/              # layout / index / result / chat / _moodkey (Jinja2)
├── static/
│   ├── style.css           # band design, mood colours, forecast strips
│   └── script.js           # push-pull bands + chat + live clock
├── utils/
│   ├── weather_api.py      # OpenWeatherMap → Open-Meteo, normalized to bands/hourly/daily
│   ├── chat_api.py         # OpenAI-compatible chat with lookup_weather tool → canned fallback
│   └── icons.py            # flat SVG weather icons
├── data/sample_queries.json
└── tests/test_app.py
```

---

## 🔌 Endpoints

| Method | Path           | Purpose                                   |
|--------|----------------|-------------------------------------------|
| GET    | `/`            | search form + chatbot + sample bands      |
| POST   | `/weather`     | render the band forecast for a city       |
| GET    | `/chat`        | standalone chat window                     |
| POST   | `/chat`        | JSON `{message}` → `{reply}` (session)     |
| POST   | `/chat/reset`  | clear conversation                         |
| GET    | `/api/weather` | JSON forecast (`?city=`)                   |

---

## ✅ Tests

```bash
pytest -q          # external APIs are monkeypatched — fast & offline
```

---

## 📦 Production notes

- **Sessions** — chat history lives in the signed cookie (small + capped). For real
  deployments use server-side sessions (e.g. `Flask-Session` + Redis).
- **Secrets** — keep them in `.env` / your platform's secret store; never commit them.
- **Hardening** — add a CSP, rate-limit `/chat` and `/weather`, validate the `city` input,
  and proxy outbound API calls so keys never reach the browser.
- **Serving** — run behind a reverse proxy with Gunicorn:

  ```bash
  gunicorn --workers 3 --bind 0.0.0.0:8000 "app:app"
  ```

---

## 📄 License

Released under the **MIT License** — see [`LICENSE`](LICENSE).
