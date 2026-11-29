"""Track intelligence.

Provides a reusable description of a circuit: braking zones, corner geometry,
the lift-and-coast window that precedes each zone, and a polyline for the
cockpit map. Both the reference plant and the web frontend consume this model,
so the definition of "where you can coast" exists in exactly one place.

The online controller only receives the per-step track packet required by the
BC Hacks interface; this richer model is what lets the replay explain each cue
and will support pre-computed strategies in future versions.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ..core.constants import LAP_LENGTH_M
from ..core.types import TrackSample
from ..core.vehicle import clamp


@dataclass(frozen=True, slots=True)
class TrackPoint:
    distance_m: float
    x_m: float
    z_m: float


#: The official track.csv has no approach-length column, so a zone without one
#: gets this window. It is the largest distance at which the scorer accepts a
#: cue (85 m) is *not* used deliberately: 60 m covers the ~40 m a car needs to
#: shed 100 km/h at 1 g plus a reaction margin, and keeps the earliest cue inside
#: the 10-85 m window instead of pinned to its edge.
DEFAULT_APPROACH_LENGTH_M = 60.0


@dataclass(frozen=True, slots=True)
class BrakingZone:
    index: int
    start_m: float
    end_m: float
    min_radius_m: float
    approach_length_m: float

    def lift_window(self, *, length_m: float, margin_m: float = 3.0) -> tuple[float, float]:
        """Distance range (within a lap) in which a lift cue is geometrically valid."""
        start = (self.start_m - self.approach_length_m + margin_m) % length_m
        end = (self.start_m - margin_m) % length_m
        return start, end


@dataclass(frozen=True, slots=True)
class TrackSnapshot:
    """Everything the dashboard needs to draw the circuit once per session."""

    length_m: float
    points: tuple[TrackPoint, ...] = field(default_factory=tuple)
    zones: tuple[BrakingZone, ...] = field(default_factory=tuple)
    corners: tuple[dict[str, Any], ...] = field(default_factory=tuple)

    def to_payload(self) -> dict[str, Any]:
        return {
            "lengthM": round(self.length_m, 2),
            "points": [
                {"distanceM": round(p.distance_m, 1), "xM": round(p.x_m, 2), "zM": round(p.z_m, 2)}
                for p in self.points
            ],
            "zones": [
                {
                    "index": z.index,
                    "startM": round(z.start_m, 1),
                    "endM": round(z.end_m, 1),
                    "minRadiusM": round(z.min_radius_m, 1),
                    "approachLengthM": round(z.approach_length_m, 1),
                }
                for z in self.zones
            ],
            "corners": list(self.corners),
        }


class TrackModel:
    """Spatially indexed view of a track CSV."""

    def __init__(self, records: Sequence[Mapping[str, Any]]) -> None:
        if not records:
            raise ValueError("TrackModel requires at least one track record")
        self._rows = [dict(row) for row in records]
        self._length_m = float(len(self._rows))
        self._zones = self._build_zones()
        self._snapshot = self._build_snapshot()

    # ------------------------------------------------------------------ accessors
    @property
    def length_m(self) -> float:
        return self._length_m

    @property
    def zones(self) -> tuple[BrakingZone, ...]:
        return self._zones

    @property
    def snapshot(self) -> TrackSnapshot:
        return self._snapshot

    def sample_at(self, distance_m: float) -> TrackSample:
        """Look up the track packet for a lap distance (1 m spatial resolution)."""
        if not self._rows:
            return TrackSample()
        index = int(clamp(round(distance_m), 0, len(self._rows) - 1))
        row = self._rows[index]
        return TrackSample(
            sector=int(row.get("sector", 1) or 1),
            grade_pct=float(row.get("grade_pct", 0.0) or 0.0),
            curvature_inv_m=float(row.get("curvature_inv_m", 0.0) or 0.0),
            corner_radius_m=float(row.get("corner_radius_m", 0.0) or 0.0),
            ref_speed_kmh=float(row.get("ref_speed_kmh", 0.0) or 0.0),
            braking_zone=int(row.get("braking_zone", 0) or 0),
            dist_to_next_brake_m=float(row.get("dist_to_next_brake_m", 0.0) or 0.0),
        )

    # ------------------------------------------------------------------ builders
    @staticmethod
    def _approach_length(row: Mapping[str, Any]) -> float:
        value = row.get("approach_length_m")
        try:
            length = float(value) if value is not None else 0.0
        except (TypeError, ValueError):
            length = 0.0
        return length if length > 0 else DEFAULT_APPROACH_LENGTH_M

    def _build_zones(self) -> tuple[BrakingZone, ...]:
        zones: list[BrakingZone] = []
        index = 0
        current_start: int | None = None
        current_min_radius = float("inf")
        for row_index, row in enumerate(self._rows):
            braking = bool(row.get("braking_zone", 0))
            radius = float(row.get("corner_radius_m", 0.0) or 0.0)
            if braking and current_start is None:
                current_start = row_index
                current_min_radius = radius if radius > 0 else float("inf")
            elif braking and current_start is not None:
                current_min_radius = min(current_min_radius, radius if radius > 0 else current_min_radius)
            elif not braking and current_start is not None:
                zones.append(
                    BrakingZone(
                        index=index,
                        start_m=float(current_start),
                        end_m=float(row_index - 1),
                        min_radius_m=0.0 if current_min_radius == float("inf") else current_min_radius,
                        approach_length_m=self._approach_length(self._rows[current_start]),
                    )
                )
                index += 1
                current_start = None
        if current_start is not None:
            zones.append(
                BrakingZone(
                    index=index,
                    start_m=float(current_start),
                    end_m=float(len(self._rows) - 1),
                    min_radius_m=0.0 if current_min_radius == float("inf") else current_min_radius,
                    approach_length_m=self._approach_length(self._rows[current_start]),
                )
            )
        return tuple(zones)

    def _build_snapshot(self) -> TrackSnapshot:
        points: list[TrackPoint] = []
        corners: list[dict[str, Any]] = []
        for row_index, row in enumerate(self._rows):
            if "pos_x_m" in row and "pos_z_m" in row:
                points.append(
                    TrackPoint(
                        distance_m=float(row_index),
                        x_m=float(row.get("pos_x_m", 0.0) or 0.0),
                        z_m=float(row.get("pos_z_m", 0.0) or 0.0),
                    )
                )
        in_corner = False
        corner_start = 0
        corner_radius = 0.0
        for row_index, row in enumerate(self._rows):
            radius = float(row.get("corner_radius_m", 0.0) or 0.0)
            tight = 0.0 < radius < 60.0
            if tight and not in_corner:
                in_corner, corner_start, corner_radius = True, row_index, radius
            elif tight and in_corner:
                corner_radius = min(corner_radius, radius)
            elif not tight and in_corner:
                corners.append(
                    {
                        "startM": corner_start,
                        "endM": row_index - 1,
                        "minRadiusM": round(corner_radius, 1),
                    }
                )
                in_corner = False
        if in_corner:
            corners.append(
                {
                    "startM": corner_start,
                    "endM": len(self._rows) - 1,
                    "minRadiusM": round(corner_radius, 1),
                }
            )
        return TrackSnapshot(
            length_m=self._length_m,
            points=tuple(points),
            zones=self._zones,
            corners=tuple(corners),
        )


def default_track_length() -> float:
    """Track length used when a dataset omits geometry metadata."""
    return float(LAP_LENGTH_M)
