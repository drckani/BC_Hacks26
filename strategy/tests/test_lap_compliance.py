"""Per-cue driver compliance and lap-status accounting.

The dashboard used to average a cumulative stint share into every lap, so a cue
missed late in the stint made the opening laps look non-compliant too. These
tests pin the corrected scope: one result per cue, attributed to the lap whose
onset frame raised it.
"""

from __future__ import annotations

from fsae_strategy.analysis.lap_analyzer import LapAnalyzer, LapSample


def _frame(
    lap: int,
    index: int,
    *,
    cue: bool = False,
    issued: bool = False,
    obeyed: bool | None = None,
) -> LapSample:
    return LapSample(
        lap=lap,
        time_s=lap * 100.0 + index * 0.1,
        lap_distance_m=index * 500.0,
        cum_energy_kwh=lap + index * 0.001,
        soc_pct=50.0 - lap,
        voltage_v=500.0,
        speed_kmh=90.0,
        lift_cue=cue,
        cue_issued=issued,
        cue_obeyed=obeyed,
        expected_energy_kwh=index * 0.01,
    )


def test_compliance_is_per_cue_not_a_cumulative_average() -> None:
    lap_one = [
        _frame(1, 0),
        _frame(1, 1, cue=True, issued=True, obeyed=True),
        _frame(1, 2),
    ]
    lap_two = [
        _frame(2, 0, cue=True, issued=True, obeyed=False),
        _frame(2, 1),
        _frame(2, 2, cue=True, issued=True, obeyed=True),
        _frame(2, 3),
    ]
    no_cues = [_frame(3, 0), _frame(3, 1)]

    laps = LapAnalyzer().analyse(lap_one + lap_two + no_cues)
    by_lap = {lap.lap: lap for lap in laps}

    assert by_lap[1].compliance_pct == 100.0
    assert by_lap[1].cues_issued == 1
    assert by_lap[1].cues_answered == 1
    assert by_lap[2].compliance_pct == 50.0
    assert by_lap[2].cues_issued == 2
    assert by_lap[2].cues_answered == 1
    # A lap with no cue has nothing to fail; it is not 0 % compliant.
    assert by_lap[3].compliance_pct is None
    assert by_lap[3].cues_issued == 0
    # The missed cue makes only its own lap red.
    assert by_lap[1].status == "GREEN"
    assert by_lap[2].status == "RED"
