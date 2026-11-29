"""Track intelligence tests: zones, approach lookups and monotonic samples."""

from __future__ import annotations

from fsae_strategy.planning.track_model import TrackModel


def _rows(length: int = 400) -> list[dict[str, float | int]]:
    rows: list[dict[str, float | int]] = []
    for index in range(length):
        braking = 100 <= index < 130
        in_corner = 130 <= index < 180
        rows.append(
            {
                "sector": 1 if index < 200 else 2,
                "grade_pct": 0.0,
                "curvature_inv_m": 1.0 / 30.0 if in_corner else 0.0,
                "corner_radius_m": 30.0 if in_corner else 0.0,
                "ref_speed_kmh": 60.0 if in_corner else 100.0,
                "braking_zone": 1 if braking else 0,
                "dist_to_next_brake_m": max(0.0, 100.0 - index) if index < 100 else 0.0,
                "approach_length_m": 60.0,
                "pos_x_m": float(index),
                "pos_z_m": float(index % 40),
            }
        )
    return rows


def test_braking_zones_are_extracted_from_flags() -> None:
    model = TrackModel(_rows())
    assert len(model.zones) == 1
    assert model.zones[0].start_m == 100
    assert model.zones[0].end_m == 129


def test_sample_lookup_is_bounded_and_typed() -> None:
    model = TrackModel(_rows())
    assert model.sample_at(-50).sector == 1
    assert model.sample_at(10_000).sector == 2
    assert model.sample_at(140).corner_radius_m == 30.0


def test_official_track_schema_loads_without_platform_columns() -> None:
    """The organiser track.csv has `lap_distance_m` and no approach length."""
    rows = _rows()
    for index, row in enumerate(rows):
        del row["approach_length_m"]
        row["lap_distance_m"] = float(index)

    model = TrackModel(rows)
    assert len(model.zones) == 1
    assert model.zones[0].approach_length_m == 60.0
    assert model.sample_at(140).corner_radius_m == 30.0
    assert model.snapshot.length_m == 400


def test_explicit_approach_length_is_preserved() -> None:
    rows = _rows()
    for row in rows:
        row["approach_length_m"] = 82.0
    assert TrackModel(rows).zones[0].approach_length_m == 82.0


def test_snapshot_contains_geometry() -> None:
    model = TrackModel(_rows())
    snapshot = model.snapshot
    assert snapshot.length_m == 400
    assert len(snapshot.points) == 400
    assert snapshot.to_payload()["zones"][0]["startM"] == 100
