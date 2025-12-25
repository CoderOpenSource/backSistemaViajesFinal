# apps/inteligencia_artificial/forecast_baseline.py
from __future__ import annotations
from pathlib import Path
from typing import Dict, List
import json, math
import pandas as pd
import numpy as np

# =========================
# Normalización de dataset
# =========================
def _read_any_dataset(path: str) -> pd.DataFrame:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"No existe el dataset: {p}")

    low = p.suffix.lower()
    if low in [".xlsx", ".xls"]:
        df = pd.read_excel(p)
    elif low == ".csv":
        df = pd.read_csv(p)
    else:
        raise ValueError("Formato no soportado: usa .csv, .xlsx o .xls")

    df = df.copy()
    df.columns = [c.strip().lower() for c in df.columns]

    # Detectar esquemas
    # Esquema 1 (tu CSV de ejemplo): fecha, ruta_code, tickets_pagados [capacidad opcional]
    if {"fecha", "ruta_code", "tickets_pagados"}.issubset(df.columns):
        df["date"]   = pd.to_datetime(df["fecha"])
        df["route"]  = df["ruta_code"].astype(str)
        df["tickets"]= pd.to_numeric(df["tickets_pagados"], errors="coerce").fillna(0).astype(int)
        if "capacity" in df.columns:
            df["capacity"] = pd.to_numeric(df["capacity"], errors="coerce").fillna(0).astype(int)
        else:
            df["capacity"] = 0

    # Esquema 2 (ocupación directa): date, route, occupied_seats [capacity requerido u opcional]
    elif {"date", "route", "occupied_seats"}.issubset(df.columns):
        df["date"]   = pd.to_datetime(df["date"])
        df["route"]  = df["route"].astype(str)
        df["tickets"]= pd.to_numeric(df["occupied_seats"], errors="coerce").fillna(0).astype(int)
        if "capacity" in df.columns:
            df["capacity"] = pd.to_numeric(df["capacity"], errors="coerce").fillna(0).astype(int)
        else:
            df["capacity"] = 0
    else:
        raise ValueError(
            "Columnas no reconocidas. Usa uno de estos esquemas:\n"
            "- fecha, ruta_code, tickets_pagados [, capacity]\n"
            "- date, route, occupied_seats [, capacity]"
        )

    # Saneos
    df = (
        df.dropna(subset=["date", "route"])
          .drop_duplicates(subset=["route", "date"])
          .sort_values(["route", "date"])
          .reset_index(drop=True)
    )
    # Si capacity viene, recorta tickets a capacity; si no viene, lo inferimos luego
    df["tickets"]  = df["tickets"].clip(lower=0)
    if df["capacity"].max() > 0:
        df["tickets"] = np.minimum(df["tickets"], df["capacity"])

    return df[["date", "route", "tickets", "capacity"]]

# =========================
# Helpers de entrenamiento
# =========================
def _weekly_means(series: pd.Series, dates: pd.Series) -> List[float]:
    d = pd.DataFrame({"y": series.values, "fecha": pd.to_datetime(dates)})
    d["w"] = d["fecha"].dt.weekday  # 0..6 (lun..dom)
    m = d.groupby("w")["y"].mean().reindex(range(7))
    m = m.fillna(m.mean())
    return [float(x) for x in m.tolist()]

def _trend_ma7_over_ma28(y: pd.Series) -> float:
    y = pd.Series(y).astype(float)
    ma7  = y.rolling(7,  min_periods=1).mean()
    ma28 = y.rolling(28, min_periods=7).mean()
    last7 = float(ma7.iloc[-1])
    last28 = float(ma28.iloc[-1]) if not (math.isnan(ma28.iloc[-1]) or ma28.iloc[-1] == 0) else None
    return float(last7 / last28) if last28 else 1.0

def _capacity_from_series(tk: pd.Series, cap_col: pd.Series | None = None) -> int:
    # Prioriza capacidad observada si existe > 0 con frecuencia
    if cap_col is not None and (cap_col.fillna(0) > 0).sum() >= 3:
        return int(cap_col.replace(0, np.nan).dropna().median())
    # Si no, p95 de tickets
    arr = pd.Series(tk).dropna().astype(float)
    if arr.empty:
        return 40
    return int(max(20, round(np.percentile(arr, 95))))

# =========================
# API de entrenamiento
# =========================
def train_and_save_baseline(dataset_path: str, models_dir: str, model_name: str = "forecast_baseline_v1.json") -> str:
    """
    Entrena baseline por ruta a partir de:
    - fecha/ruta_code/tickets_pagados  (o)
    - date/route/occupied_seats
    (capacity opcional; si falta, se infiere por p95 de tickets)

    Guarda JSON con:
      { "routes": {
          "SCZ->CBA": {
            "capacity": ...,
            "ma7_base": ...,
            "weekly_means": [..7..],
            "weekly_global_mean": ...,
            "trend": ...,
            "last_date": "YYYY-MM-DD"
          }, ...
      }}
    """
    df = _read_any_dataset(dataset_path)
    df = df.sort_values(["route", "date"]).reset_index(drop=True)

    models: Dict[str, dict] = {"model_type": "baseline_ma7_weekly_trend", "version": "v1", "routes": {}, "meta": {
        "source_file": str(dataset_path),
        "normalized_cols": ["date","route","tickets","capacity"],
    }}

    for route, g in df.groupby("route", sort=False):
        g = g.sort_values("date").copy()
        y = g["tickets"].astype(float)

        # base y factores
        ma7   = y.rolling(7,  min_periods=1).mean()
        ma7_base = float(ma7.iloc[-1])
        trend = _trend_ma7_over_ma28(y)
        weekly_means = _weekly_means(y, g["date"])
        weekly_global_mean = float(y.mean() or 0.0)
        last_date = g["date"].max().date().isoformat()

        capacity = _capacity_from_series(y, g["capacity"] if "capacity" in g.columns else None)

        models["routes"][route] = {
            "capacity": int(capacity),
            "ma7_base": float(ma7_base),
            "weekly_means": weekly_means,
            "weekly_global_mean": float(weekly_global_mean),
            "trend": float(trend),
            "last_date": last_date,
        }

    outdir = Path(models_dir)
    outdir.mkdir(parents=True, exist_ok=True)
    out_path = outdir / model_name
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(models, f, ensure_ascii=False, indent=2)
    return str(out_path)

# =========================
# API de inferencia
# =========================
def load_and_forecast(model_path: str, horizon_days: int = 14) -> pd.DataFrame:
    p = Path(model_path)
    if not p.exists():
        raise FileNotFoundError(f"No existe el modelo: {p}")
    with open(p, "r", encoding="utf-8") as f:
        model = json.load(f)

    routes = model.get("routes", {})
    if not routes:
        return pd.DataFrame(columns=["route", "date", "yhat", "capacity"])

    rows = []
    for route, prm in routes.items():
        cap = int(prm["capacity"])
        base = float(prm["ma7_base"])
        weekly_means = prm["weekly_means"]
        weekly_global = float(prm["weekly_global_mean"])
        trend = float(prm["trend"])
        last_date = pd.to_datetime(prm["last_date"]).date()

        for d in range(1, horizon_days + 1):
            dt = last_date + pd.Timedelta(days=d)
            w = dt.weekday()  # 0..6
            season_adj = float(weekly_means[w]) - weekly_global
            yhat = base + season_adj + 0.25 * trend * d
            yhat = max(0.0, min(cap, round(yhat)))
            rows.append({"route": route, "date": dt.isoformat(), "yhat": yhat, "capacity": cap})

    return pd.DataFrame(rows)
