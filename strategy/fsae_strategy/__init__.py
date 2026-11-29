"""FSAE EV race strategy engine.

A UI-independent, dependency-free implementation of the BC Hacks energy
budgeting and lift-and-coast strategy. Import surface::

    from fsae_strategy import StrategyEngine, StrategyConfig

    engine = StrategyEngine()
    decision = engine.step(telemetry, track)   # rich decision for the platform
    payload = engine.step_payload(telemetry, track)  # {"lift_cue": 0 | 1}
"""

from __future__ import annotations

from .analysis.lap_analyzer import LapAnalyzer, LapSample, LapSummary
from .bc_hacks import BC_HacksSubmission, build_submission
from .control.driver_state import DriverStatePolicy, DriverStateResolver
from .control.energy_governor import EnergyGovernor, GovernorConfig, GovernorState
from .control.explanation import Explanation, build_explanation
from .control.hysteresis import HysteresisConfig, HysteresisController
from .control.lap_learning import (
    LapEnergyRecord,
    LapLearner,
    LearningConfig,
    LearningState,
)
from .core.constants import (
    CONTROL_RATE_HZ,
    LAP_LENGTH_M,
    MIN_FINISH_SOC_PCT,
    PACK_CAPACITY_KWH,
    TARGET_FINISH_SOC_PCT,
    TOTAL_LAPS,
)
from .core.types import (
    BudgetState,
    BudgetStatus,
    DriverCue,
    DriverState,
    EnergyPrediction,
    LiftPlan,
    StrategyDecision,
    StrategyMode,
    TelemetrySample,
    TrackSample,
)
from .core.vehicle import PackModel, open_circuit_voltage
from .energy.budget import BudgetPolicy, EnergyBudgetManager
from .energy.predictor import EnergyPredictor, LinearEnergyPredictor, PredictorConfig
from .engine import STRATEGY_VERSION, StrategyConfig, StrategyEngine, build_default_engine
from .input.telemetry_filter import FilterConfig, TelemetryFilter
from .planning.lift_planner import LiftPlanner, PlannerConfig
from .planning.track_model import BrakingZone, TrackModel, TrackSnapshot
from .replay.replay_controller import PlaybackState, ReplayController

__all__ = [
    "BC_HacksSubmission",
    "BudgetPolicy",
    "BudgetState",
    "BudgetStatus",
    "BrakingZone",
    "CONTROL_RATE_HZ",
    "DriverCue",
    "DriverState",
    "DriverStatePolicy",
    "DriverStateResolver",
    "EnergyBudgetManager",
    "Explanation",
    "LapEnergyRecord",
    "LapLearner",
    "LearningConfig",
    "LearningState",
    "EnergyGovernor",
    "EnergyPrediction",
    "EnergyPredictor",
    "FilterConfig",
    "GovernorConfig",
    "GovernorState",
    "HysteresisConfig",
    "HysteresisController",
    "LAP_LENGTH_M",
    "LapAnalyzer",
    "LapSample",
    "LapSummary",
    "LiftPlan",
    "LiftPlanner",
    "LinearEnergyPredictor",
    "MIN_FINISH_SOC_PCT",
    "PACK_CAPACITY_KWH",
    "PackModel",
    "PlannerConfig",
    "PlaybackState",
    "PredictorConfig",
    "ReplayController",
    "STRATEGY_VERSION",
    "StrategyConfig",
    "StrategyDecision",
    "StrategyEngine",
    "StrategyMode",
    "TARGET_FINISH_SOC_PCT",
    "TOTAL_LAPS",
    "TelemetryFilter",
    "TelemetrySample",
    "TrackModel",
    "TrackSample",
    "TrackSnapshot",
    "build_default_engine",
    "build_explanation",
    "build_submission",
    "open_circuit_voltage",
]
