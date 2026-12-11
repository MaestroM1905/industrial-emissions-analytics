"""
Analytics calculations (pure pandas - no database needed, fully unit-testable).

Rules from the design spec:
  * Production and emissions are interval TOTALS, so they are summed when aggregated.
  * Emission intensity = total emissions / total production for the period.
    It is NEVER an average of interval intensities.
  * Intensity is undefined (NaN) when production is zero.
  * Readings are equally spaced (2 h), so ordinary averages are sufficient.

Expected input columns (as stored in the graph / CSV):
  reading_id, plant_id, timestamp (UTC), product_id, production_kg, emission_kg,
  emission_intensity, process_temp_c, capacity_utilization_pct
"""
import numpy as np
import pandas as pd

READINGS_PER_DAY = 12
PERIODS = {"daily": "D", "weekly": "W-MON", "monthly": "MS"}


def prepare(df: pd.DataFrame) -> pd.DataFrame:
    """Return a sorted copy with a timezone-aware UTC timestamp column."""
    out = df.copy()
    out["timestamp"] = pd.to_datetime(out["timestamp"], utc=True)
    return out.sort_values(["plant_id", "timestamp"]).reset_index(drop=True)


def _intensity(emission, production):
    """emission / production, NaN where production is zero."""
    prod = pd.Series(production, dtype="float64")
    em = pd.Series(emission, dtype="float64")
    return (em / prod.where(prod > 0)).to_numpy()


def aggregate(df: pd.DataFrame, period: str = "daily", by_plant: bool = True) -> pd.DataFrame:
    """
    Daily / weekly / monthly totals and intensity.

    Weeks start on Monday. `complete` is False for partial periods at the edges of
    the data (e.g. a week with only 3 days), so charts can grey them out.
    """
    if period not in PERIODS:
        raise ValueError(f"period must be one of {list(PERIODS)}")
    d = prepare(df)
    kw = {"label": "left", "closed": "left"} if period == "weekly" else {}
    grouper = pd.Grouper(key="timestamp", freq=PERIODS[period], **kw)
    keys = (["plant_id"] if by_plant else []) + [grouper]

    g = d.groupby(keys).agg(
        production_kg=("production_kg", "sum"),
        emission_kg=("emission_kg", "sum"),
        intervals=("reading_id", "count"),
        stopped_intervals=("production_kg", lambda s: int((s == 0).sum())),
    ).reset_index()
    g = g[g["intervals"] > 0].reset_index(drop=True)
    g = g.rename(columns={"timestamp": "period_start"})
    g["emission_intensity"] = _intensity(g["emission_kg"], g["production_kg"])

    if period == "daily":
        expected = READINGS_PER_DAY
    elif period == "weekly":
        expected = READINGS_PER_DAY * 7
    else:
        expected = g["period_start"].dt.days_in_month * READINGS_PER_DAY
    g["complete"] = g["intervals"] == expected
    return g


def rolling_intensity(daily: pd.DataFrame, window: int = 7) -> pd.DataFrame:
    """
    Rolling intensity over `window` days = rolling SUM of emissions / rolling SUM of
    production (not a mean of daily ratios). Needs the output of aggregate(..., 'daily').
    """
    out = daily.sort_values(["plant_id", "period_start"]).copy()
    parts = []
    for _, g in out.groupby("plant_id", sort=False):
        e = g["emission_kg"].rolling(window, min_periods=window).sum()
        p = g["production_kg"].rolling(window, min_periods=window).sum()
        g = g.assign(rolling_intensity=_intensity(e, p))
        parts.append(g)
    res = pd.concat(parts)
    res.attrs["window_days"] = window
    return res


def intensity_vs_baseline(monthly: pd.DataFrame) -> pd.DataFrame:
    """
    Percentage change of each period's intensity vs the plant's FIRST COMPLETE period.
    Lets plants in different industries be compared fairly on one chart.
    """
    out = monthly.sort_values(["plant_id", "period_start"]).copy()
    base = (out[out["complete"]].groupby("plant_id")["emission_intensity"].first())
    out["baseline_intensity"] = out["plant_id"].map(base)
    out["pct_vs_baseline"] = (out["emission_intensity"] / out["baseline_intensity"] - 1) * 100
    return out


def correlation(df: pd.DataFrame, x: str = "production_kg", y: str = "emission_kg",
                running_only: bool = True) -> pd.DataFrame:
    """
    Pearson correlation between two columns, per plant, with sample size n.
    running_only=True drops stopped intervals, which would otherwise inflate r.
    """
    d = prepare(df)
    if running_only:
        d = d[d["production_kg"] > 0]
    rows = []
    for pid, g in d.groupby("plant_id"):
        r = g[x].corr(g[y]) if len(g) > 2 else np.nan
        rows.append({"plant_id": pid, "x": x, "y": y, "pearson_r": r, "n": len(g)})
    return pd.DataFrame(rows)


def zscore_anomalies(df: pd.DataFrame, column: str = "emission_intensity",
                     group: tuple = ("plant_id", "product_id"),
                     threshold: float = 3.0) -> pd.DataFrame:
    """
    Z-score outlier flags. The baseline is calculated per plant AND product, because
    different products legitimately run at different intensities. Stopped intervals
    (null intensity) are never flagged. Uses the sample standard deviation.
    """
    d = prepare(df)
    grp = d.groupby(list(group))[column]
    mean, std = grp.transform("mean"), grp.transform("std")
    d["z_score"] = (d[column] - mean) / std.where(std > 0)
    d["is_anomaly"] = d["z_score"].abs() > threshold
    return d


def evaluate_against_events(flagged: pd.DataFrame, events: pd.DataFrame,
                            event_type: str = "emission_spike") -> dict:
    """
    Compare detector output with the generator's ground-truth events.
    recall    = share of injected events with at least one flagged interval
    precision = share of flagged intervals that fall inside an injected event
    """
    ev = events[events["event_type"] == event_type].copy()
    ev["start"] = pd.to_datetime(ev["start"], utc=True)
    ev["end"] = pd.to_datetime(ev["end"], utc=True)
    hits = flagged[flagged["is_anomaly"]].reset_index(drop=True)

    in_event = np.zeros(len(hits), dtype=bool)
    detected = 0
    for e in ev.itertuples():
        m = ((hits["plant_id"] == e.plant_id) & (hits["timestamp"] >= e.start)
             & (hits["timestamp"] <= e.end)).to_numpy()
        detected += int(m.any())
        in_event |= m
    true_pos = int(in_event.sum())
    return {
        "events": len(ev), "events_detected": detected,
        "recall": detected / len(ev) if len(ev) else np.nan,
        "flagged": len(hits), "flagged_in_events": true_pos,
        "precision": true_pos / len(hits) if len(hits) else np.nan,
    }


def mix_adjusted_intensity(df: pd.DataFrame, period: str = "monthly") -> pd.DataFrame:
    """
    Intensity with the PRODUCT MIX held constant.

    Raw plant intensity moves when the plant switches between products with different
    emission factors, even if nothing about its efficiency changed. Here each product's
    intensity in a period is weighted by that product's share of the plant's production
    over the WHOLE data range, so only genuine within-product changes remain.
    If a product was not made in a period, the weights of the products that were made
    are renormalised (see products_present).
    """
    if period not in PERIODS:
        raise ValueError(f"period must be one of {list(PERIODS)}")
    d = prepare(df)
    kw = {"label": "left", "closed": "left"} if period == "weekly" else {}
    grouper = pd.Grouper(key="timestamp", freq=PERIODS[period], **kw)

    pp = (d.groupby(["plant_id", "product_id", grouper])
            .agg(production_kg=("production_kg", "sum"), emission_kg=("emission_kg", "sum"))
            .reset_index().rename(columns={"timestamp": "period_start"}))
    pp = pp[pp["production_kg"] > 0].copy()
    pp["product_intensity"] = pp["emission_kg"] / pp["production_kg"]

    tot = d.groupby(["plant_id", "product_id"])["production_kg"].sum().rename("w").reset_index()
    tot["w"] = tot["w"] / tot.groupby("plant_id")["w"].transform("sum")
    pp = pp.merge(tot, on=["plant_id", "product_id"])
    pp["wI"] = pp["w"] * pp["product_intensity"]

    adj = (pp.groupby(["plant_id", "period_start"])
             .agg(wI=("wI", "sum"), w=("w", "sum"), products_present=("product_id", "nunique"))
             .reset_index())
    adj["mix_adjusted_intensity"] = adj["wI"] / adj["w"]

    raw = aggregate(df, period)[["plant_id", "period_start", "emission_intensity", "complete"]]
    out = raw.merge(adj[["plant_id", "period_start", "mix_adjusted_intensity", "products_present"]],
                    on=["plant_id", "period_start"], how="left")
    return out


def stress_test_detector(df: pd.DataFrame, magnitudes=(1.1, 1.2, 1.3, 1.5, 2.0),
                         thresholds=(2.5, 3.0, 3.5, 4.0), n_events: int = 60, seed: int = 0,
                         exclude_events: pd.DataFrame | None = None) -> pd.DataFrame:
    """
    How does the Z-score detector cope with SUBTLE problems?
    For each spike magnitude, multiplies the emissions of `n_events` random running
    intervals by that factor, runs the detector at each threshold and reports
    recall/precision against the spikes just injected.

    exclude_events: ground-truth events already in the data (e.g. the generator's
    spikes). Those rows are dropped first so they are not counted as false alarms.
    """
    d = prepare(df)
    if exclude_events is not None and len(exclude_events):
        ev = exclude_events.copy()
        ev["start"] = pd.to_datetime(ev["start"], utc=True)
        ev["end"] = pd.to_datetime(ev["end"], utc=True)
        drop = np.zeros(len(d), dtype=bool)
        for e in ev[ev["event_type"] == "emission_spike"].itertuples():
            drop |= ((d["plant_id"] == e.plant_id) & (d["timestamp"] >= e.start)
                     & (d["timestamp"] <= e.end)).to_numpy()
        d = d[~drop].reset_index(drop=True)

    rng = np.random.default_rng(seed)
    running = d.index[d["production_kg"] > 0].to_numpy()
    rows = []
    for m in magnitudes:
        t = d.copy()
        idx = rng.choice(running, size=n_events, replace=False)
        t.loc[idx, "emission_kg"] = t.loc[idx, "emission_kg"] * m
        t["emission_intensity"] = t["emission_kg"] / t["production_kg"].where(t["production_kg"] > 0)
        injected = t.loc[idx, ["plant_id", "timestamp"]].reset_index(drop=True)
        events = pd.DataFrame({"plant_id": injected["plant_id"], "event_type": "emission_spike",
                               "start": injected["timestamp"], "end": injected["timestamp"]})
        for th in thresholds:
            r = evaluate_against_events(zscore_anomalies(t, threshold=th), events)
            rows.append({"magnitude": m, "threshold": th, "recall": r["recall"],
                         "precision": r["precision"], "flagged": r["flagged"],
                         "events": r["events"]})
    return pd.DataFrame(rows)
