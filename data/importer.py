"""Excel (.xlsx/.xls) and CSV file import helpers with multi-sheet inspection."""

from __future__ import annotations

from io import BytesIO
from typing import BinaryIO, List, Optional
import pandas as pd


def list_excel_sheets(file_bytes: bytes, filename: str) -> List[str]:
    """Return worksheet names for an uploaded Excel workbook (empty list for CSV)."""
    lower = filename.lower()
    if lower.endswith(".csv"):
        return []
    if lower.endswith(".xlsx"):
        xl = pd.ExcelFile(BytesIO(file_bytes), engine="openpyxl")
        return list(xl.sheet_names)
    if lower.endswith(".xls"):
        xl = pd.ExcelFile(BytesIO(file_bytes))
        return list(xl.sheet_names)
    raise ValueError("Unsupported file format. Please upload .xlsx, .xls, or .csv.")


def read_uploaded_table(
    file_bytes: bytes,
    filename: str,
    sheet_name: Optional[str] = None,
) -> pd.DataFrame:
    """Load a DataFrame from raw uploaded file bytes (CSV or specific Excel worksheet)."""
    lower = filename.lower()
    buf = BytesIO(file_bytes)
    if lower.endswith(".csv"):
        df = pd.read_csv(buf)
    elif lower.endswith(".xlsx"):
        df = pd.read_excel(buf, sheet_name=sheet_name or 0, engine="openpyxl")
    elif lower.endswith(".xls"):
        df = pd.read_excel(buf, sheet_name=sheet_name or 0)
    else:
        raise ValueError("Unsupported file format. Please upload .xlsx, .xls, or .csv.")
    # Ensure uniform string column names so PyArrow / st.dataframe never emits mixed-type warnings
    df.columns = [str(c) for c in df.columns]
    return df


def load_tabular_file(file_obj: BinaryIO, filename: str, sheet_name: Optional[str] = None) -> pd.DataFrame:
    """Convenience wrapper accepting a file-like object."""
    return read_uploaded_table(file_obj.read(), filename, sheet_name=sheet_name)
