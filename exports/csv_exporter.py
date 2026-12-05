"""Memory-efficient CSV export utilities for raw Monte Carlo iterations and summary tables."""

from __future__ import annotations

from core.simulation import SimulationResult
from exports.excel_exporter import get_exportable_raw_df


def export_raw_csv(sim_result: SimulationResult) -> bytes:
    """Export all simulated Monte Carlo iterations (applicable columns only) to UTF-8 CSV bytes."""
    return get_exportable_raw_df(sim_result).to_csv(index=False).encode("utf-8")


def export_statistics_csv(sim_result: SimulationResult) -> bytes:
    """Export descriptive & financial risk statistics table to UTF-8 CSV bytes."""
    return sim_result.stats.to_table().to_csv(index=False).encode("utf-8")
