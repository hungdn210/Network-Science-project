"""Load settings and derive independent streams for directed null models."""

from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path
import tomllib

import numpy as np

from .config import PROJECT_ROOT, load_project


class NullStream(IntEnum):
    PAIR = 0
    EVENT = 1
    SYNTHETIC = 2
    BENCHMARK = 3
    EVENT_SWITCH = 4
    G2_FEASIBILITY = 5


@dataclass(frozen=True)
class PairSettings:
    triangle_probability: float
    warmup_sweeps: int
    thin_sweeps: int
    chains: int
    samples_per_chain: int

    def __post_init__(self):
        if not 0 <= self.triangle_probability <= 1:
            raise ValueError("Triangle probability must be in [0, 1]")
        if self.warmup_sweeps < 0 or min(self.thin_sweeps, self.chains, self.samples_per_chain) < 1:
            raise ValueError("Pair settings require nonnegative warmup and positive thinning and draws")


@dataclass(frozen=True)
class EventSettings:
    chains: int
    samples_per_chain: int
    max_attempts_per_sample: int
    switch_warmup_sweeps: int = 12
    switch_thin_sweeps: int = 1
    cycle_probability: float = 0.10

    def __post_init__(self):
        if min(self.chains, self.samples_per_chain, self.max_attempts_per_sample) < 1:
            raise ValueError("Event settings require positive chains, draws, and attempt limit")
        if self.switch_warmup_sweeps < 0 or self.switch_thin_sweeps < 1:
            raise ValueError("Event switch settings require nonnegative warmup and positive thinning")
        if not 0 < self.cycle_probability < 1:
            raise ValueError("The event switch sampler must use both move types")


@dataclass(frozen=True)
class DiagnosticSettings:
    min_ess: int
    max_rhat: float
    interval_mass: float
    acf_lags: int
    nodes: int
    arcs: int
    minority_share: float
    within_side_probability: float
    pareto_shape: float
    max_weight: float
    benchmark_nodes: int
    benchmark_arcs: int
    benchmark_sweeps: int


@dataclass(frozen=True)
class ValidationSettings:
    alpha: float
    exact_draws_per_chain: int
    pair_thin_sweeps: int
    pair_reducible_thin_sweeps: int
    exact_mixing_tolerance: float
    exact_mean_se_multiplier: float
    event_benchmark_arcs: int
    event_benchmark_overlapping_nodes: int
    event_benchmark_draws_per_chain: int
    event_benchmark_tolerance: float


@dataclass(frozen=True)
class NullSettings:
    seed: int
    pair: PairSettings
    event: EventSettings
    diagnostics: DiagnosticSettings
    validation: ValidationSettings


def load_nulls(project: Path = PROJECT_ROOT) -> NullSettings:
    with (project / "config/nulls.toml").open("rb") as stream:
        settings = tomllib.load(stream)
    pair = PairSettings(**settings["pair"])
    if not 0 < pair.triangle_probability < 1:
        raise ValueError("The configured pair null must use both move types")
    return NullSettings(
        load_project(project)["seeds"]["nulls"], pair, EventSettings(**settings["event"]),
        DiagnosticSettings(**settings["diagnostics"]), ValidationSettings(**settings["validation"]),
    )


def null_rng(seed: int, stream: NullStream, chain: int = 0) -> np.random.Generator:
    """Use a distinct SeedSequence spawn key for each sampler and chain."""
    return np.random.default_rng(np.random.SeedSequence(seed, spawn_key=(int(stream), chain)))
