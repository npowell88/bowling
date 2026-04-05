# Toy Bowling

A webcam-driven bowling scoreboard for toy bowling sets. Press a button after
each throw and a cloud vision model (Gemini 2.5 Pro) counts how many pins are
still standing. The web UI handles traditional 10-pin scoring, up to 6 players,
strike/spare celebrations, and prompts players to reset pins between turns.

## Features

- **Webcam pin counting** using Gemini 2.5 Pro vision, with majority voting
  across 3 samples for consistency.
- **Web UI** (Flask) with a traditional bowling scoreboard — 10 frames,
  strike/spare handling, running totals, 10th-frame bonus throws.
- **1–6 players** per game.
- **Auto-verified pin resets**: the player presses "Pins Ready", the computer
  confirms all 10 are standing before letting the next throw happen.
- **Keyboard shortcuts**: `V` to verify setup, `Space` to capture a throw.
- **Strike/spare celebrations** (CSS animations, offline-friendly).
- **CLI tool** (`count_pins.py`) for one-shot pin counting from the webcam.

## Setup

```bash
sudo apt install python3-pip python3-venv v4l-utils
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

export GEMINI_API_KEY=your_key_here   # https://aistudio.google.com/apikey
```

## Run the scoreboard

```bash
python app.py
# open http://localhost:5000
```

Environment variables:

| Variable             | Default | Purpose                                  |
|----------------------|---------|------------------------------------------|
| `GEMINI_API_KEY`     | —       | required                                 |
| `BOWLING_DEVICE`     | `0`     | webcam `/dev/videoN` index               |
| `BOWLING_SAMPLES`    | `3`     | votes per pin count                      |
| `BOWLING_SAVE_JPEG`  | unset   | if set, saves captured JPEGs to this path |

## CLI usage

```bash
./count_pins.py                             # prints integer and exits
./count_pins.py --samples 5 --debug         # more voting + see model reasoning
./count_pins.py --save /tmp/last.jpg        # also dump the JPEG we sent
```

List attached webcams with `v4l2-ctl --list-devices`.

## How it works

1. **Capture**: OpenCV grabs N frames from `/dev/video0` after a brief warmup.
2. **Downsample**: long edge resized to 1536 px, JPEG encoded at quality 85.
3. **Ask Gemini**: parallel API calls, each frame enumerated pin-by-pin with a
   prompt that warns about the foreshortening trap (a pin lying on the floor
   pointing at the camera *looks* vertical).
4. **Majority vote**: the most common count wins.
5. **Scoring**: the Flask app keeps game state in memory, applies standard
   10-pin rules, and renders the scoreboard via a small JS client.

## License

GPL v3 — see [LICENSE](LICENSE).
