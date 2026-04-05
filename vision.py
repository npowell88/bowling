"""Webcam capture + Gemini vision for counting standing toy bowling pins."""

import base64
import re
import sys
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

import cv2
import requests

GEMINI_MODEL = "gemini-2.5-pro"
GEMINI_FALLBACK_MODEL = "gemini-2.5-flash"


def _model_url(model: str) -> str:
    return (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{model}:generateContent"
    )


# HTTP status codes we should retry on (transient server-side / rate-limit issues).
_RETRYABLE = {429, 500, 502, 503, 504}
_MAX_ATTEMPTS = 4
PROMPT = (
    "This image shows toy bowling pins (a full set has 10). Your task is "
    "to count ONLY the pins that are still STANDING UPRIGHT on their base.\n"
    "\n"
    "CRITICAL RULES:\n"
    "- DO count a pin only if it is vertical, balanced on its base.\n"
    "- DO NOT count any pin that has been knocked over, tipped, or is "
    "lying on its side on the floor.\n"
    "- DO NOT count balls, toys, or any other objects — only pins.\n"
    "- When in doubt about whether a pin is standing or fallen, DO NOT "
    "count it.\n"
    "\n"
    "BEWARE THE FORESHORTENING TRAP: A pin lying flat on the floor with "
    "its long axis pointing TOWARD the camera can look vertical in the "
    "image, but it is NOT standing — it is fallen. Clues that a pin is "
    "actually lying down (not standing): its base (wide end) is touching "
    "the floor at a point NEAR the camera while its top points away (or "
    "vice versa); it casts a shadow along the floor rather than beside "
    "itself; it appears at the same floor level as other clearly-fallen "
    "pins; a standing pin has its wide base planted flat on the floor "
    "with the narrow top elevated ABOVE the floor line.\n"
    "\n"
    "Respond in this EXACT format, enumerating every pin you see:\n"
    "Pin 1: <color>, <location in frame> — STANDING or KNOCKED OVER (brief reason)\n"
    "Pin 2: ...\n"
    "...\n"
    "COUNT: <integer>\n"
    "\n"
    "The COUNT line must be the last line and contain only the integer "
    "number of STANDING pins."
)
LONG_EDGE_PX = 1536
JPEG_QUALITY = 85


class VisionError(Exception):
    pass


def capture_frames(device: int, n: int):
    cap = cv2.VideoCapture(device)
    if not cap.isOpened():
        raise VisionError(f"could not open video device {device}")
    try:
        for _ in range(5):
            ok, _ = cap.read()
            if not ok:
                raise VisionError(f"failed to read warmup frame from device {device}")
        frames = []
        for _ in range(n):
            ok, frame = cap.read()
            if not ok:
                raise VisionError(f"failed to read frame from device {device}")
            frames.append(frame)
        return frames
    finally:
        cap.release()


def downsample(frame):
    h, w = frame.shape[:2]
    scale = LONG_EDGE_PX / max(h, w)
    if scale < 1.0:
        frame = cv2.resize(
            frame,
            (int(w * scale), int(h * scale)),
            interpolation=cv2.INTER_AREA,
        )
    ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
    if not ok:
        raise VisionError("JPEG encoding failed")
    return buf.tobytes()


def _ask_gemini(jpeg_bytes: bytes, api_key: str):
    payload = {
        "contents": [
            {
                "parts": [
                    {"text": PROMPT},
                    {
                        "inline_data": {
                            "mime_type": "image/jpeg",
                            "data": base64.b64encode(jpeg_bytes).decode(),
                        }
                    },
                ]
            }
        ],
        "generationConfig": {
            "temperature": 0,
            "maxOutputTokens": 8192,
            "thinkingConfig": {"thinkingBudget": 4096},
        },
    }

    # Try the primary model with backoff, then fall back to Flash if Pro is
    # unavailable. Each attempt doubles the wait: 1s, 2s, 4s.
    attempts = [
        (GEMINI_MODEL, 0.0),
        (GEMINI_MODEL, 1.0),
        (GEMINI_MODEL, 2.0),
        (GEMINI_FALLBACK_MODEL, 0.0),
    ]
    last_err = None
    for model, delay in attempts:
        if delay:
            time.sleep(delay)
        try:
            resp = requests.post(
                _model_url(model),
                params={"key": api_key},
                json=payload,
                timeout=60,
            )
        except requests.RequestException as e:
            last_err = f"network error calling {model}: {e}"
            continue
        if resp.ok:
            break
        if resp.status_code in _RETRYABLE:
            last_err = f"{model} api {resp.status_code}: {resp.text[:200]}"
            continue
        # Non-retryable error (auth, bad request, etc.) — fail fast.
        raise VisionError(f"gemini api {resp.status_code}: {resp.text}")
    else:
        raise VisionError(f"gemini unavailable after retries; last: {last_err}")
    model_used = model
    data = resp.json()
    try:
        text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
    except (KeyError, IndexError):
        raise VisionError(f"unexpected gemini response: {data}")
    for line in reversed(text.splitlines()):
        m = re.search(r"COUNT:\s*(\d+)", line)
        if m:
            return int(m.group(1)), text, model_used
        stripped = line.strip().rstrip(".")
        if stripped.isdigit():
            return int(stripped), text, model_used
    raise VisionError(f"no count found in response: {text!r}")


def count_standing_pins(api_key: str, device: int = 0, samples: int = 3,
                        save_jpeg_path: str | None = None):
    """Capture `samples` frames, majority-vote the counts.

    Returns dict with keys: count, votes, reasonings, jpeg_bytes (first frame).
    Raises VisionError on any failure.
    """
    frames = capture_frames(device, samples)
    jpegs = [downsample(f) for f in frames]
    if save_jpeg_path:
        for i, jb in enumerate(jpegs):
            path = save_jpeg_path if samples == 1 else f"{save_jpeg_path}.{i}"
            with open(path, "wb") as f:
                f.write(jb)
    with ThreadPoolExecutor(max_workers=samples) as pool:
        results = list(pool.map(lambda j: _ask_gemini(j, api_key), jpegs))
    votes = [r[0] for r in results]
    reasonings = [r[1] for r in results]
    models_used = [r[2] for r in results]
    winner, _ = Counter(votes).most_common(1)[0]
    used_fallback = any(m != GEMINI_MODEL for m in models_used)
    return {
        "count": winner,
        "votes": votes,
        "reasonings": reasonings,
        "models_used": models_used,
        "used_fallback": used_fallback,
        "jpeg_bytes": jpegs[0],
    }
