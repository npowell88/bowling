"""Flask scoreboard UI for the toy-bowling pin counter."""

import os
import threading
import time

from flask import Flask, Response, jsonify, render_template, request

from game import Game
from vision import VisionError, count_standing_pins

app = Flask(__name__)

# Single in-memory game. This app expects one lane / one game at a time.
_lock = threading.Lock()
_game: Game | None = None
_vision_busy = False
_last_jpeg: bytes | None = None
_last_jpeg_time: float = 0.0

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
    global _vision_busy, _last_jpeg, _last_jpeg_time
    with _lock:
        if _vision_busy:
            raise VisionError("camera is already in use")
        _vision_busy = True
    try:
        save_path = os.environ.get("BOWLING_SAVE_JPEG") or None
        result = count_standing_pins(
            _api_key(), device=DEVICE, samples=SAMPLES, save_jpeg_path=save_path
        )
        with _lock:
            _last_jpeg = result["jpeg_bytes"]
            _last_jpeg_time = time.time()
        return result
    finally:
        with _lock:
            _vision_busy = False


@app.route("/api/last_frame.jpg")
def last_frame():
    with _lock:
        jpeg = _last_jpeg
        ts = _last_jpeg_time
    if jpeg is None:
        return ("no frame captured yet", 404)
    return Response(
        jpeg,
        mimetype="image/jpeg",
        headers={
            "Cache-Control": "no-store",
            "X-Capture-Time": str(ts),
        },
    )


@app.route("/api/preview", methods=["POST"])
def preview():
    """Capture a frame WITHOUT calling the model — just to position the camera."""
    global _vision_busy, _last_jpeg, _last_jpeg_time
    with _lock:
        if _vision_busy:
            return jsonify({"error": "camera is already in use"}), 409
        _vision_busy = True
    try:
        from vision import capture_frames, downsample
        frames = capture_frames(DEVICE, 1)
        jpeg = downsample(frames[0])
        with _lock:
            _last_jpeg = jpeg
            _last_jpeg_time = time.time()
        return jsonify({"ok": True, "ts": _last_jpeg_time})
    except VisionError as e:
        return jsonify({"error": str(e)}), 500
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
            "models_used": result["models_used"],
            "used_fallback": result["used_fallback"],
            "frame_ts": _last_jpeg_time,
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
            "models_used": result["models_used"],
            "used_fallback": result["used_fallback"],
            "frame_ts": _last_jpeg_time,
            "game": _game.to_dict(),
        })


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=False)
