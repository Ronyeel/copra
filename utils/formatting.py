"""Formatting helpers for Philippine Peso (PHP), percentages, and numbers."""

from __future__ import annotations

import math
from typing import Optional


def format_php(value: Optional[float], decimals: int = 2) -> str:
    """Format a numeric value in Philippine Peso notation (e.g., ₱25,000.00)."""
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return "N/A"
    if value < 0:
        return f"-₱{abs(value):,.{decimals}f}"
    return f"₱{value:,.{decimals}f}"


def format_php_ascii(value: Optional[float], decimals: int = 2) -> str:
    """Format a numeric value in ASCII-safe PHP notation for PDF standard fonts."""
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return "N/A"
    if value < 0:
        return f"-PHP {abs(value):,.{decimals}f}"
    return f"PHP {value:,.{decimals}f}"


def format_pct(probability: Optional[float], decimals: int = 2) -> str:
    """Format a probability in [0, 1] as a percentage string."""
    if probability is None or (isinstance(probability, float) and not math.isfinite(probability)):
        return "N/A"
    return f"{probability * 100.0:.{decimals}f}%"


def format_number(value: Optional[float], decimals: int = 2) -> str:
    """Format a general number with thousands separators."""
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return "N/A"
    return f"{value:,.{decimals}f}"
