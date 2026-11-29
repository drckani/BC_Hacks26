#!/usr/bin/env python3
"""Host-side serial bridge: live decisions -> ESP32 LED bar.

The fallback transport for a paddock with no Wi-Fi. It connects to the same
``/api/v1/live`` WebSocket the cockpit uses, feeds it a CSV at 1x, and writes one
short line per decision to the serial port:

    PUSH | LIFT:<segments> | CRIT | FAULT | OFF

``OFF`` is sent whenever the strategy is deliberately silent (braking, braking
zone, tight corner, no approach), which is how the bar stays dark exactly when
the rubric says it must.

    python firmware/serial_bridge.py --port /dev/ttyUSB0 --csv datasets/hid_test_1_nominal_push.csv

Requires ``pyserial`` and ``websockets``. The bridge never invents a state: if
the socket or the port drops, it says so and exits non-zero rather than leaving
the bar showing a stale cue.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from stream_hid import read_rows  # noqa: E402  (same CSV parser as the streamer)

try:
    import serial  # type: ignore[import-not-found]
except ImportError:  # pragma: no cover - optional dependency
    serial = None  # type: ignore[assignment]

try:
    import websockets
except ImportError:  # pragma: no cover - optional dependency
    websockets = None  # type: ignore[assignment]


def frame_for(reply: dict) -> str:
    """Map one decision to a single line the firmware parses."""
    if reply.get("status") == "fault":
        return "FAULT"
    if reply.get("brakeCue") == 1:
        return "OFF"
    if reply.get("liftCue") != 1:
        return "OFF"
    if reply.get("mode") == "ENERGY_CRITICAL":
        return "CRIT"
    # Segment count carries urgency without any animation.
    severity = float(reply.get("driverState", {}).get("severity", 0.0) or 0.0)
    return f"LIFT:{5 if severity > 0.6 else 3}"


async def run(args: argparse.Namespace) -> int:
    if websockets is None:
        print("pip install websockets", file=sys.stderr)
        return 2
    if serial is None:
        print("pip install pyserial", file=sys.stderr)
        return 2
    rows = read_rows(Path(args.csv))
    if not rows:
        print(f"no usable rows in {args.csv}", file=sys.stderr)
        return 2

    port = serial.Serial(args.port, args.baud, timeout=1.0)
    try:
        async with websockets.connect(args.url) as socket:
            await socket.recv()  # ready
            previous = None
            sent = 0
            for row in rows:
                if previous is not None:
                    await asyncio.sleep(max(0.0, (row.get("time_s", 0.0) - previous) / args.speed))
                previous = row.get("time_s", 0.0)
                await socket.send(json.dumps({"telemetry": row}))
                reply = json.loads(await asyncio.wait_for(socket.recv(), timeout=1.0))
                if reply.get("type") != "decision":
                    continue
                port.write((frame_for(reply) + "\n").encode("ascii"))
                sent += 1
            port.write(b"OFF\n")
            print(f"forwarded {sent} decisions to {args.port}")
    finally:
        port.close()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--csv", required=True)
    parser.add_argument("--url", default="ws://127.0.0.1:8000/api/v1/live")
    parser.add_argument("--port", default="/dev/ttyUSB0")
    parser.add_argument("--baud", type=int, default=115200)
    parser.add_argument("--speed", type=float, default=1.0)
    args = parser.parse_args()
    return asyncio.run(run(args))


if __name__ == "__main__":
    raise SystemExit(main())
