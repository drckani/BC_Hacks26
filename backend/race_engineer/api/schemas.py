"""Response models for the platform API.

Only small, stable payloads are modelled. The replay payload is a large numeric
frame array whose shape is documented in ``docs/api.md`` and mirrored by the
TypeScript contracts in ``shared/src/contracts.ts``; validating tens of
thousands of frames through Pydantic would add latency for no safety gain
because the frames are produced by our own simulator.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


def to_camel(value: str) -> str:
    head, *tail = value.split("_")
    return head + "".join(part.capitalize() for part in tail)


class ApiModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class SessionInfo(ApiModel):
    id: str
    label: str
    description: str
    kind: str = "stint"
    available: bool = True
    lap_count: int | None = None
    sample_count: int | None = None
    duration_s: float | None = None
    start_soc_pct: float | None = None
    error: str | None = None


class HealthResponse(ApiModel):
    status: str = "ok"
    strategy_version: str
    datasets_available: bool
    sessions_available: int


class LimitEnvelope(ApiModel):
    min_finish_soc_pct: float = Field(alias="minFinishSocPct")
    cutoff_voltage_v: float = Field(alias="cutoffVoltageV")
    max_dc_power_kw: float = Field(alias="maxDcPowerKw")


class LearningDescriptor(ApiModel):
    tolerance_kwh: float
    base_step_m: float
    escalation: float
    max_bias_m: float
    confidence_laps: int


class GovernorDescriptor(ApiModel):
    deadband_kwh: float
    smoothing_alpha: float
    gain_m_per_kwh: float
    max_adjust_m: float
    slew_m_per_s: float
    maturity_s: float


class StrategyDescriptor(ApiModel):
    version: str
    control_period_s: float
    target_finish_soc_pct: float
    reserve_floor_pct: float
    approach_window_m: list[float]
    critical_approach_window_m: list[float]
    min_cue_speed_kmh: float
    min_corner_radius_m: float
    save_enter_pressure_pct: float
    save_exit_pressure_pct: float
    critical_soc_pct: float
    critical_voltage_v: float
    filter_alpha: float
    limits: LimitEnvelope
    lift_band_m: list[float]
    base_lift_m: float
    cue_pulse_periods_s: list[float]
    learning: LearningDescriptor
    governor: GovernorDescriptor
