"""Conservative chart selection for actual SQLite result data."""
import re

import pandas as pd
import plotly.express as px


def chart_for(frame, choice):
    """Return a display kind, its value, and an optional explanation."""
    if choice == "Table":
        return "table", None, ""
    if frame.empty:
        return "table", None, "There are no rows to chart."
    if choice == "Auto" and frame.shape == (1, 1) and pd.api.types.is_numeric_dtype(frame.iloc[:, 0]):
        value = frame.iat[0, 0]
        if pd.notna(value) and float("-inf") < value < float("inf"):
            return "metric", (frame.columns[0], value), ""
    if len(frame.columns) != 2 or not frame.columns.is_unique:
        return "table", None, "Charts need one label column and one numeric value column."

    x, y = frame.columns
    if not pd.api.types.is_numeric_dtype(frame[y]) and pd.api.types.is_numeric_dtype(frame[x]):
        x, y = y, x
    if not pd.api.types.is_numeric_dtype(frame[y]):
        return "table", None, "A numeric value column is required."
    data = frame[[x, y]].dropna()
    data = data[data[y].between(float("-inf"), float("inf"), inclusive="neither")].copy()
    if data.empty or not data[x].is_unique or not data[x].map(lambda value: isinstance(value, (str, int, float))).all():
        return "table", None, "Charts need distinct labels and finite numeric values."

    labels = data[x].astype(str)
    dates = None
    if labels.map(lambda value: bool(re.fullmatch(r"\d{4}(?:-\d{2}(?:-\d{2})?)?", value))).all():
        padded = labels.map(lambda value: value + {4: "-01-01", 7: "-01"}.get(len(value), ""))
        if not pd.api.types.is_numeric_dtype(data[x]) or re.search(r"\byear\b|_year\b", x, re.I):
            parsed = pd.to_datetime(padded, format="%Y-%m-%d", errors="coerce")
            if parsed.notna().all() and parsed.is_unique:
                dates = parsed
    if choice == "Line" or (choice == "Auto" and dates is not None):
        if dates is None or len(data) < 2:
            return "table", None, "A line chart needs at least two distinct dates or years."
        data[x] = dates
        return "chart", px.line(data.sort_values(x), x=x, y=y, markers=True), ""
    if choice == "Pie":
        if (not 2 <= len(data) <= 8 or not data[y].gt(0).all()
                or not labels.is_unique or dates is not None):
            return "table", None, "A pie chart needs two to eight distinct categories with positive values."
        data[x] = labels
        return "chart", px.pie(data, names=x, values=y), ""
    if len(data) > 50 or (choice == "Auto" and pd.api.types.is_numeric_dtype(data[x])):
        return "table", None, "A bar chart needs a small set of categorical labels."
    data[x] = labels
    return "chart", px.bar(data, x=x, y=y), ""


def csv_bytes(frame):
    return frame.to_csv(index=False).encode("utf-8")
