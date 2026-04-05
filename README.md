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

## Setup on Ubuntu (fresh machine)

Tested on Ubuntu 22.04 and 24.04.

### 1. Install system dependencies

```bash
sudo apt update
sudo apt install -y git python3 python3-pip python3-venv v4l-utils \
                    libgl1 libglib2.0-0
```

`libgl1` and `libglib2.0-0` are needed by OpenCV; `v4l-utils` lets you list
your webcams.

### 2. Give your user access to the webcam

On Ubuntu, `/dev/video*` devices are owned by the `video` group. Add your
user and log out/in (or reboot) for it to take effect:

```bash
sudo usermod -aG video $USER
```

Verify the webcam is detected:

```bash
v4l2-ctl --list-devices
# should list something like "USB Camera ... /dev/video0"
```

### 3. Clone the repo and install Python dependencies

```bash
git clone https://github.com/npowell88/bowling.git
cd bowling
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

### 4. Get a Gemini API key

Create one at https://aistudio.google.com/apikey (free tier available). Then:

```bash
export GEMINI_API_KEY=your_key_here
```

To persist it across sessions, append that line to `~/.bashrc`.

### 5. Test the webcam + vision pipeline

```bash
./count_pins.py --save /tmp/test.jpg
# should print an integer (number of standing pins in the camera view)
# inspect /tmp/test.jpg to confirm the webcam is framed correctly
```

If this works, the hard part is done.

## Run the scoreboard

```bash
python app.py
# open http://localhost:5000 in a browser
```

The app binds to `0.0.0.0:5000` by default, so you can also open it from
another device on the same network at `http://<host-ip>:5000`. If you have a
firewall enabled (`ufw`), allow the port:

```bash
sudo ufw allow 5000/tcp
```

### Optional: run on boot (systemd)

Create `/etc/systemd/system/bowling.service`:

```ini
[Unit]
Description=Toy Bowling Scoreboard
After=network.target

[Service]
Type=simple
User=YOUR_USERNAME
WorkingDirectory=/home/YOUR_USERNAME/bowling
Environment=GEMINI_API_KEY=your_key_here
ExecStart=/home/YOUR_USERNAME/bowling/.venv/bin/python app.py
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

Then:

```bash
sudo systemctl enable --now bowling
sudo systemctl status bowling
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
