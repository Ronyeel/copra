# Input Data Directory — Copra Income Risk Simulator

This directory is intended for user-supplied historical datasets covering Camarines Norte copra production (preferably 2021–2025).

## Research Integrity Notice

**No fabricated agricultural records or synthetic PCA statistics are bundled with this repository.**

All empirical datasets must be provided by the researcher from documented sources (e.g., Philippine Coconut Authority [PCA] Camarines Norte office, Philippine Statistics Authority [PSA] farmgate price series, or primary farm-level survey records).

## Supported Dataset Categories

1. **Historical Copra Yield** (`kg/cycle` per reference farm — do not treat provincial production totals as individual farm-level yields unless a documented conversion basis is applied)
2. **Historical Farmgate Selling Prices** (`PHP/kg`, Camarines Norte farmgate level)
3. **Historical Production Costs** (`PHP/cycle`, itemized as Labor, Harvesting, Drying, Transportation, Other, or documented total production cost without double-counting)
4. **Historical Farm-Level Income** (`PHP/cycle`, optional independent dataset used exclusively for empirical validation)

## Supported File Formats

- Comma-Separated Values (`.csv`)
- Microsoft Excel (`.xlsx`)

## Recommended Columns

| Dataset | Recommended Columns |
|---|---|
| Yield | `date` / `period`, `province` / `municipality`, `yield_kg`, `unit`, `farm_id` |
| Selling Price | `date` / `period`, `province`, `price_php_per_kg`, `unit`, `source` |
| Production Cost | `date` / `period`, `labor_php`, `harvesting_php`, `drying_php`, `transport_php`, `other_php`, `total_cost_php` |
| Farm-Level Income | `date` / `period`, `province`, `net_income_php`, `farm_id` |
