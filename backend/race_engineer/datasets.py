"""Dataset discovery and loading.

The API is dataset-driven: sessions are CSV files on disk, not hard-coded runs.
Competition files keep their official names, so a team can drop the BC Hacks
package into ``datasets/`` and the platform picks it up with zero code changes.
"""

from __future__ import annotations

import io
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pandas as pd

from fsae_strategy.planning.track_model import TrackModel

TRACK_FILENAME = "track.csv"


@dataclass(frozen=True, slots=True)
class SessionDefinition:
    """Metadata describing one telemetry dataset."""

    id: str
    filename: str
    label: str
    description: str
    kind: str = "stint"
    ir_scale: float = 1.0


#: Ordered catalogue presented in the UI. The first entry is the benchmark used
#: by the default session so the cockpit opens on a representative stint.
SESSION_DEFINITIONS: tuple[SessionDefinition, ...] = (
    SessionDefinition(
        id="lift-coast-benchmark",
        filename="BC_Hacks_Lift_and_cost.csv",
        label="Lift & Coast Benchmark",
        description=(
            "Balanced static lift-and-coast reference stint. The platform default: "
            "clean energy margin with representative driver behaviour."
        ),
    ),
    SessionDefinition(
        id="time-optimal",
        filename="BC_Hacks_time_optimized.csv",
        label="Time-Optimal",
        description=(
            "Minimum-time reference trace calibrated at 5 % finish; the controller "
            "still plans to its 13 % policy reserve."
        ),
    ),
    SessionDefinition(
        id="aggressive-early",
        filename="BC_Hacks_hard_push_and_recover_drive.csv",
        label="Aggressive Early Stint",
        description="Hard push through laps 1-7; dynamic re-budgeting required afterwards.",
    ),
    SessionDefinition(
        id="unmanaged-flatout",
        filename="BC_Hacks_unmanaged_energy.csv",
        label="Unmanaged Flat-Out",
        description="Full-attack baseline that exhausts the pack before the flag.",
    ),
    SessionDefinition(
        id="noisy-high-ir",
        filename="BC_Hacks_noisy_data.csv",
        label="Noisy / High IR",
        description="Sensor noise and raised internal resistance: filter robustness test.",
        ir_scale=1.25,
    ),
    SessionDefinition(
        id="hid-nominal-push",
        filename="hid_test_1_nominal_push.csv",
        label="HID 1 - Nominal Push",
        description="Single lap at 78 % SoC: clean cueing on high-speed straights.",
        kind="single-lap",
    ),
    SessionDefinition(
        id="hid-low-soc",
        filename="hid_test_2_low_soc_sag.csv",
        label="HID 2 - Low SoC Sag",
        description="Single lap from 8.2 % SoC: critical reserve and voltage-floor signalling.",
        kind="single-lap",
    ),
    SessionDefinition(
        id="hid-noisy",
        filename="hid_test_3_noisy_chatter.csv",
        label="HID 3 - Noisy Chatter",
        description="Single lap with noisy bus sensors: hysteresis and filter stability.",
        kind="single-lap",
        ir_scale=1.25,
    ),
)

COMPARISON_LABELS = {
    "lift-coast-benchmark": "conservative reference",
    "time-optimal": "minimum-time reference",
    "unmanaged-flatout": "unmanaged baseline",
}


@dataclass(frozen=True, slots=True)
class TelemetryDataset:
    definition: SessionDefinition
    frame: pd.DataFrame

    @property
    def lap_count(self) -> int:
        """Number of laps in this trace, not the highest lap number.

        HID excerpts are single laps numbered e.g. 21, so using ``max(lap)``
        would claim a 21-lap stint and wreck both the prediction horizon and
        the budget normalisation.
        """
        return int(self.frame["lap"].nunique()) if "lap" in self.frame else 0

    @property
    def start_lap(self) -> int:
        return int(self.frame["lap"].min()) if "lap" in self.frame else 1

    @property
    def sample_count(self) -> int:
        return int(len(self.frame))

    @property
    def duration_s(self) -> float:
        if self.frame.empty or "time_s" not in self.frame:
            return 0.0
        return float(self.frame["time_s"].iloc[-1])

    @property
    def start_soc_pct(self) -> float:
        return float(self.frame["soc_pct"].iloc[0]) if not self.frame.empty else 100.0


def _read_clean_csv(path: Path) -> pd.DataFrame:
    """Read a challenge CSV, tolerating export artefacts.

    The official harness strips escaped underscores and leading metadata; the
    platform does the same so any BC Hacks file loads unmodified.
    """
    raw = path.read_bytes()
    marker = raw.find(b"time_s")
    if marker < 0:
        marker = raw.find(b"time\\_s")
    text = raw[max(marker, 0) :].decode("utf-8", errors="ignore").replace("\\_", "_")
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if not lines:
        raise ValueError(f"Empty dataset: {path.name}")

    frame = pd.read_csv(io.StringIO("\n".join(lines)), on_bad_lines="skip")
    frame.columns = [str(column).strip() for column in frame.columns]
    for column in frame.columns:
        if column == "stint_phase":
            continue
        frame[column] = pd.to_numeric(frame[column], errors="coerce")

    required = ["lap_distance_m", "speed_kmh"]
    missing = [column for column in required if column not in frame.columns]
    if missing:
        raise ValueError(f"{path.name} is missing required columns: {missing}")

    frame = frame.dropna(subset=["lap_distance_m", "speed_kmh"]).reset_index(drop=True)
    if frame.empty:
        raise ValueError(f"Dataset has no usable rows: {path.name}")

    # Keep only the first stint if a file concatenates multiple runs.
    if "time_s" in frame.columns:
        resets = frame.index[frame["time_s"].diff() < -1.0].tolist()
        if resets:
            frame = frame.iloc[: resets[0]].reset_index(drop=True)

    for column, fallback in (
        ("lap", 1),
        ("total_distance_m", 0.0),
        ("throttle_pct", 0.0),
        ("brake_pct", 0.0),
        ("soc_pct", 100.0),
        ("cum_energy_kwh", 0.0),
        ("bus_voltage_v", 500.0),
        ("bus_current_a", 0.0),
        ("dc_power_kw", 0.0),
        ("g_lat", 0.0),
        ("g_long", 0.0),
        ("pos_x_m", 0.0),
        ("pos_z_m", 0.0),
    ):
        if column not in frame.columns:
            frame[column] = fallback
        frame[column] = frame[column].fillna(fallback)

    if "lap" in frame.columns:
        frame["lap"] = frame["lap"].clip(lower=1).astype(int)
    return frame


def _track_records(frame: pd.DataFrame) -> Sequence[Mapping[str, Any]]:
    return frame.to_dict(orient="records")


class DatasetRepository:
    """Loads and caches the datasets published to the platform."""

    def __init__(self, datasets_dir: Path) -> None:
        self._dir = datasets_dir
        self._cache: dict[str, TelemetryDataset] = {}
        self._track: TrackModel | None = None

    @property
    def directory(self) -> Path:
        return self._dir

    def available(self) -> bool:
        return (self._dir / TRACK_FILENAME).is_file()

    def session_infos(self) -> list[dict[str, Any]]:
        infos: list[dict[str, Any]] = []
        for definition in SESSION_DEFINITIONS:
            path = self._dir / definition.filename
            exists = path.is_file()
            info: dict[str, Any] = {
                "id": definition.id,
                "label": definition.label,
                "description": definition.description,
                "kind": definition.kind,
                "available": exists,
            }
            if exists:
                try:
                    dataset = self.load(definition.id)
                    info.update(
                        {
                            "lapCount": dataset.lap_count,
                            "sampleCount": dataset.sample_count,
                            "durationS": round(dataset.duration_s, 1),
                            "startSocPct": round(dataset.start_soc_pct, 2),
                        }
                    )
                except (ValueError, OSError) as error:  # pragma: no cover - defensive
                    info.update({"available": False, "error": str(error)})
            infos.append(info)
        return infos

    def load(self, session_id: str) -> TelemetryDataset:
        definition = self._definition(session_id)
        cached = self._cache.get(session_id)
        if cached is not None:
            return cached
        path = self._dir / definition.filename
        if not path.is_file():
            raise FileNotFoundError(
                f"Dataset '{definition.filename}' is not available in {self._dir}"
            )
        dataset = TelemetryDataset(definition=definition, frame=_read_clean_csv(path))
        self._cache[session_id] = dataset
        return dataset

    def track(self) -> TrackModel:
        if self._track is not None:
            return self._track
        path = self._dir / TRACK_FILENAME
        if not path.is_file():
            raise FileNotFoundError(f"Track geometry not found: {path}")
        frame = pd.read_csv(path)
        for column in frame.columns:
            frame[column] = pd.to_numeric(frame[column], errors="coerce")
        frame = frame.dropna(subset=["dist_to_next_brake_m"]).reset_index(drop=True)
        if frame.empty:
            raise ValueError("track.csv contains no usable rows")
        self._track = TrackModel(_track_records(frame))
        return self._track

    @staticmethod
    def _definition(session_id: str) -> SessionDefinition:
        for definition in SESSION_DEFINITIONS:
            if definition.id == session_id:
                return definition
        raise KeyError(f"Unknown session '{session_id}'")


def is_finite(value: Any) -> bool:
    """Small guard used when serialising simulated values."""
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False
