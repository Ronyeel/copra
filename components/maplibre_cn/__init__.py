"""Bidirectional MapLibre GL JS Streamlit component for Camarines Norte."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional
import streamlit.components.v1 as components


_COMPONENT_DIR = Path(__file__).resolve().parent
_maplibre_cn_component = components.declare_component(
    "maplibre_camarines_norte",
    path=str(_COMPONENT_DIR),
)


def render_camarines_norte_map(
    geojson: Dict[str, Any],
    colors: Dict[str, str],
    heights: Dict[str, int],
    tooltips: Dict[str, str],
    selected_id: Optional[str] = None,
    legend: Optional[Dict[str, Any]] = None,
    height: int = 500,
    key: str = "cn_maplibre_map",
) -> Optional[str]:
    """Render the interactive MapLibre GL JS map and return the clicked municipality `muni_id`."""
    return _maplibre_cn_component(
        geojson=geojson,
        colors=colors,
        heights=heights,
        tooltips=tooltips,
        selected_id=selected_id or "",
        legend=legend or {},
        height=height,
        key=key,
        default=selected_id,
    )
