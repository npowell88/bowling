"""Flask scoreboard UI for the toy-bowling pin counter."""

import os
import threading

from flask import Flask, jsonify, render_template, request

from game import Game
from vision import VisionError, count_standing_pins

app = Flask(__name__)

# Single in-memory game. This app expects one lane / one game at a time.
_lock = threading.Lock()
_game: Game | None = None
_vision_busy = False

DEVICE = int(os.environ.get("BOWLING_DEVICE", "0"))
SAMPLES = int(os.environ.get("BOWLING_SAMPLES", "3"))


def _api_key():
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("GEMINI_API_KEY environment variable not set")
    return key


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/game", methods=["GET"])
def get_game():
    with _lock:
        if _game is None:
            return jsonify({"state": "no_game"})
        return jsonify({"state": "active", "game": _game.to_dict()})


@app.route("/api/game", methods=["POST"])
def new_game():
    global _game
    names = request.json.get("players", [])
    names = [n.strip() for n in names if n and n.strip()]
    if not names:
        return jsonify({"error": "need at least one player name"}), 400
    if len(names) > 6:
        return jsonify({"error": "max 6 players"}), 400
    with _lock:
        _game = Game(names)
        return jsonify({"state": "active", "game": _game.to_dict()})


@app.route("/api/game", methods=["DELETE"])
def end_game():
    global _game
    with _lock:
        _game = None
    return jsonify({"state": "no_game"})


def _capture_count():
    """Run vision capture outside the lock (it's slow)."""
    global _vision_busy
    with _lock:
        if _vision_busy:
            raise VisionError("camera is already in use")
        _vision_busy = True
    try:
        save_path = os.environ.get("BOWLING_SAVE_JPEG") or None
        return count_standing_pins(
            _api_key(), device=DEVICE, samples=SAMPLES, save_jpeg_path=save_path
        )
    finally:
        with _lock:
            _vision_busy = False


@app.route("/api/verify_setup", methods=["POST"])
def verify_setup():
    with _lock:
        if _game is None:
            return jsonify({"error": "no active game"}), 400
        if _game.phase != "setup_pins":
            return jsonify({"error": f"not in setup_pins phase (phase={_game.phase})"}), 400
    try:
        result = _capture_count()
    except VisionError as e:
        return jsonify({"error": str(e)}), 500
    with _lock:
        ok = _game.verify_setup(result["count"])
        return jsonify({
            "verified": ok,
            "standing": result["count"],
            "votes": result["votes"],
            "game": _game.to_dict(),
        })


@app.route("/api/throw", methods=["POST"])
def throw():
    with _lock:
        if _game is None:
            return jsonify({"error": "no active game"}), 400
        if _game.phase != "throwing":
            return jsonify({"error": f"not in throwing phase (phase={_game.phase})"}), 400
    try:
        result = _capture_count()
    except VisionError as e:
        return jsonify({"error": str(e)}), 500
    with _lock:
        event = _game.record_throw(result["count"])
        return jsonify({
            "event": event,
            "votes": result["votes"],
            "game": _game.to_dict(),
        })


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
