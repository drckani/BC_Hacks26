#!/usr/bin/env python3
"""Stream a telemetry CSV into the live endpoint at 1x real time.

This is the host-side half of the judging demo: it opens a WebSocket to
``/api/v1/live``, sends one row every 100 ms exactly as recorded, and reports
the per-frame round-trip latency and any frame it could not deliver.

    python scripts/stream_hid.py datasets/hid_test_1_nominal_push.csv
    python scripts/stream_hid.py --url ws://127.0.0.1:8000/api/v1/live --speed 1.0 file.csv
    python scripts/stream_hid.py --loop 1 file.csv        # repeat once

Exit status is 1 if any frame was dropped or the p99 round trip exceeded
``--max-p99-ms`` (20 ms by default), which is what CI checks.

Requires ``websockets`` (already a dependency of the API test harness).
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import statistics
import sys
import time
from pathlib import Path

try:
    import websockets
except ImportError as error:  # pragma: no cover - dependency hint
    print("pip install websockets", file=sys.stderr)
    raise SystemExit(2) from error

TELEMETRY_FIELDS = (
    "time_s",
    "lap",
    "lap_distance_m",
    "total_distance_m",
    "speed_kmh",
    "throttle_pct",
    "brake_pct",
    "bus_voltage_v",
    "bus_current_a",
    "soc_pct",
    "cum_energy_kwh",
    "g_lat",
    "g_long",
)


def read_rows(path: Path) -> list[dict[str, float]]:
    raw = path.read_bytes()
    marker = raw.find(b"time_s")
    if marker < 0:
        marker = raw.find(b"time\\_s")
    text = raw[max(marker, 0) :].decode("utf-8", errors="ignore").replace("\\_", "_")
    reader = csv.DictReader(text.splitlines())
    rows: list[dict[str, float]] = []
    for record in reader:
        row: dict[str, float] = {}
        for field in TELEMETRY_FIELDS:
            if field in record and record[field] not in ("", None):
                try:
                    row[field] = float(record[field])
                except ValueError:
                    continue
        if "lap_distance_m" in row:
            row.setdefault("total_laps", 22.0)
            rows.append(row)
    return rows


async def stream(
    *,
    url: str,
    rows: list[dict[str, float]],
    speed: float,
    loops: int,
    max_p99_ms: float,
) -> int:
    latencies: list[float] = []
    dropped = 0
    decisions = 0
    async with websockets.connect(url, max_queue=None) as socket:
        ready = json.loads(await socket.recv())
        if ready.get("type") != "ready":
            print(f"unexpected handshake: {ready}", file=sys.stderr)
            return 2
        print(f"connected: {ready.get('protocol')} ({url})")
        previous: float | None = None
        for loop in range(loops):
            for row in rows:
                if previous is not None and speed > 0:
                    await asyncio.sleep(max(0.0, (row.get("time_s", 0.0) - previous) / speed))
                previous = row.get("time_s", 0.0)
                started = time.perf_counter()
                await socket.send(json.dumps({"telemetry": row}))
                try:
                    reply = json.loads(await asyncio.wait_for(socket.recv(), timeout=1.0))
                except (TimeoutError, json.JSONDecodeError):
                    dropped += 1
                    continue
                if reply.get("type") == "decision":
                    decisions += 1
                    latencies.append((time.perf_counter() - started) * 1000.0)
                else:
                    dropped += 1
            print(f"loop {loop + 1}/{loops}: {decisions} decisions, {dropped} dropped")

    if latencies:
        ordered = sorted(latencies)
        p50 = statistics.median(ordered)
        p99 = ordered[max(0, int(round(0.99 * (len(ordered) - 1))))]
        print(
            f"frames {len(rows) * loops}, decisions {decisions}, dropped {dropped}, "
            f"p50 {p50:.2f} ms, p99 {p99:.2f} ms, max {ordered[-1]:.2f} ms"
        )
        if p99 > max_p99_ms:
            print(f"p99 {p99:.2f} ms exceeds {max_p99_ms:.0f} ms", file=sys.stderr)
            return 1
    return 1 if dropped else 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("csv", type=Path, help="telemetry CSV to stream")
    parser.add_argument("--url", default="ws://127.0.0.1:8000/api/v1/live")
    parser.add_argument("--speed", type=float, default=1.0, help="1.0 = real time")
    parser.add_argument("--loop", type=int, default=1)
    parser.add_argument("--max-p99-ms", type=float, default=20.0)
    args = parser.parse_args()

    rows = read_rows(args.csv)
    if not rows:
        print(f"no usable rows in {args.csv}", file=sys.stderr)
        return 2
    return asyncio.run(
        stream(
            url=args.url,
            rows=rows,
            speed=args.speed,
            loops=args.loop,
            max_p99_ms=args.max_p99_ms,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())
