#!/usr/bin/env python3
"""CLI: capture a webcam frame, ask Gemini how many pins are standing."""

import argparse
import os
import sys

from vision import VisionError, count_standing_pins


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", type=int, default=0, help="video device index")
    parser.add_argument("--save", metavar="PATH", help="save downsampled JPEG(s) here")
    parser.add_argument("--debug", action="store_true", help="print model reasoning to stderr")
    parser.add_argument("--samples", type=int, default=3, help="number of frames to capture and vote on (default 3)")
    args = parser.parse_args()

    if args.samples < 1:
        sys.exit("error: --samples must be >= 1")
    api_key = os.environ.get("GEMINI_API_KEY")
    if not api_key:
        sys.exit("error: GEMINI_API_KEY environment variable not set")

    try:
        result = count_standing_pins(
            api_key,
            device=args.device,
            samples=args.samples,
            save_jpeg_path=args.save,
        )
    except VisionError as e:
        sys.exit(f"error: {e}")

    if args.debug:
        for i, reasoning in enumerate(result["reasonings"]):
            print(f"--- sample {i + 1}/{args.samples} ---", file=sys.stderr)
            print(reasoning, file=sys.stderr)
            print("--- end sample ---", file=sys.stderr)
        print(f"--- votes: {result['votes']} → {result['count']} ---", file=sys.stderr)
    print(result["count"])


if __name__ == "__main__":
    main()
