"""Midi Medical Chatbot: web server.

Run:  python app.py   then open http://127.0.0.1:5000
"""
import hashlib
import os

from flask import Flask, jsonify, render_template, request, url_for

import engine

# Static files live in public/static so Vercel can serve them from its CDN.
app = Flask(__name__, static_folder="public/static", static_url_path="/static")


def _asset_version():
    """Changes on every deploy (or local edit), so browsers can cache files for a year."""
    if os.environ.get("VERCEL_DEPLOYMENT_ID"):
        return os.environ["VERCEL_DEPLOYMENT_ID"][-10:]
    digest = hashlib.sha1()
    for name in ("style.css", "app.js"):
        path = os.path.join(app.static_folder, name)
        if os.path.exists(path):
            with open(path, "rb") as f:
                digest.update(f.read())
    return digest.hexdigest()[:10]


ASSET_VERSION = _asset_version()


@app.context_processor
def _assets():
    return {"asset": lambda name: url_for("static", filename=name, v=ASSET_VERSION)}


def _answers_and_days():
    data = request.get_json(silent=True) or {}
    answers = engine.Answers.parse(data)
    days = data.get("days", 0)
    if not isinstance(days, int) or not 0 <= days <= 365:
        raise ValueError("Days must be a whole number between 1 and 365.")
    return data, answers, days


@app.errorhandler(ValueError)
def bad_request(err):
    return jsonify(error=str(err)), 400


@app.get("/")
def index():
    return render_template(
        "index.html",
        symptom_count=len(engine.SYMPTOMS),
        condition_count=engine.CONDITION_COUNT,
    )


@app.get("/api/symptoms")
def symptoms():
    exclude = [s for s in request.args.get("exclude", "").split(",") if s]
    limit = request.args.get("limit", "10")
    limit = min(int(limit), 20) if limit.isdigit() and int(limit) > 0 else 10
    res = jsonify(engine.search(request.args.get("q", ""), exclude, limit))
    # The symptom list only changes with a new deploy, so browsers and the CDN may keep answers.
    res.headers["Cache-Control"] = "public, max-age=3600, s-maxage=86400"
    return res


@app.post("/api/next")
def next_question():
    data, answers, days = _answers_and_days()
    if not answers.yes:
        raise ValueError("Add at least one symptom first.")
    asked = data.get("asked", 0)
    if not isinstance(asked, int) or asked < 0:
        raise ValueError("'asked' must be a non-negative whole number.")
    return jsonify(engine.next_step(answers, days, asked))


@app.post("/api/result")
def result():
    _, answers, days = _answers_and_days()
    if not answers.yes:
        raise ValueError("Add at least one symptom first.")
    if days < 1:
        raise ValueError("Days must be a whole number between 1 and 365.")
    return jsonify(engine.result(answers, days))


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False)
