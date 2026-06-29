"""
Flask backend for the Weather Forecast + Chatbot app.

Routes
------
GET  /              landing page: search form + chatbot widget
POST /weather       handle city search -> render the band-style forecast
GET  /chat          standalone chat window
POST /chat          (JSON) send a message, get a reply; history kept in session
POST /chat/reset    clear the conversation
GET  /api/weather   (JSON) machine-readable forecast, handy for tests/integrations
"""
from flask import (Flask, render_template, request, jsonify, session,
                   redirect, url_for)

from config import Config
from utils.weather_api import get_weather, short_context, WeatherError
from utils.chat_api import ask as chat_ask


def create_app() -> Flask:
    """Application factory — keeps setup modular and testable."""
    app = Flask(__name__)
    app.config.from_object(Config)

    # ------------------------------ pages ------------------------------------
    @app.route("/")
    def index():
        return render_template("index.html", last_city=session.get("last_city"))

    @app.route("/weather", methods=["POST"])
    def weather():
        city = (request.form.get("city") or "").strip()
        if not city:
            return render_template("index.html",
                                   error="Type a city to see its forecast.")
        try:
            data = get_weather(city)
        except WeatherError as exc:
            return render_template("index.html", error=str(exc), last_city=city)

        # Keep only a tiny context string in the cookie (not the whole payload).
        session["last_city"] = city
        session["wx_ctx"] = short_context(data)
        return render_template("result.html", weather=data)

    @app.route("/chat", methods=["GET"])
    def chat_page():
        return render_template("chat.html",
                               history=session.get("chat", []),
                               last_city=session.get("last_city"))

    # ------------------------------ chat API ---------------------------------
    @app.route("/chat", methods=["POST"])
    def chat_send():
        payload = request.get_json(silent=True) or {}
        message = (payload.get("message") or "").strip()
        if not message:
            return jsonify({"error": "Message cannot be empty."}), 400

        history = session.get("chat", [])
        reply = chat_ask(message, history, session.get("wx_ctx"))

        history.append({"role": "user", "content": message})
        history.append({"role": "assistant", "content": reply})
        session["chat"] = history[-Config.MAX_CHAT_HISTORY:]
        return jsonify({"reply": reply})

    @app.route("/chat/reset", methods=["POST"])
    def chat_reset():
        session.pop("chat", None)
        return jsonify({"ok": True})

    # ---------------------------- weather API --------------------------------
    @app.route("/api/weather")
    def api_weather():
        city = (request.args.get("city") or "").strip()
        if not city:
            return jsonify({"error": "Pass ?city=<name>"}), 400
        try:
            return jsonify(get_weather(city))
        except WeatherError as exc:
            return jsonify({"error": str(exc)}), 404

    # ---------------------------- error pages --------------------------------
    @app.errorhandler(404)
    def not_found(_):
        return render_template("index.html",
                               error="That page doesn't exist — try a search."), 404

    @app.errorhandler(500)
    def server_error(_):
        return render_template("index.html",
                               error="Something went wrong on our end. Please retry."), 500

    return app


app = create_app()

# if __name__ == "__main__":
#     # debug=True is for local development only.
#     app.run(debug=True, host="127.0.0.1", port=5000)
if __name__ == "__main__":
    # debug=True is for local development only.
    import os
    port = int(os.environ.get("PORT", 5000))  # Render sets PORT automatically
    app.run(debug=True, host="0.0.0.0", port=port)

