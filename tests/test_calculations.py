"""Unit tests for analytics/calculations.py - expected values are worked out by hand."""
import numpy as np
import pandas as pd
import pytest

from analytics import calculations as c


def make(rows):
    """rows: (plant, 'YYYY-MM-DD HH:MM', product, production, emission)"""
    df = pd.DataFrame(rows, columns=["plant_id", "timestamp", "product_id", "production_kg", "emission_kg"])
    df["reading_id"] = df.plant_id + "-" + df.timestamp.str.replace(r"[-: ]", "", regex=True)
    df["timestamp"] = pd.to_datetime(df.timestamp, utc=True)
    return df


def test_intensity_uses_totals_not_mean_of_ratios():
    # interval 1: 100 kg -> 50 (0.5);  interval 2: 900 kg -> 900 (1.0)
    # mean of ratios = 0.75 (WRONG); totals: 950 / 1000 = 0.95 (RIGHT)
    df = make([("A", "2026-06-01 00:00", "p", 100, 50), ("A", "2026-06-01 02:00", "p", 900, 900)])
    d = c.aggregate(df, "daily")
    assert d.loc[0, "production_kg"] == 1000
    assert d.loc[0, "emission_kg"] == 950
    assert d.loc[0, "emission_intensity"] == pytest.approx(0.95)


def test_zero_production_gives_nan_intensity_and_is_counted():
    df = make([("A", "2026-06-01 00:00", "p", 0, 10), ("A", "2026-06-01 02:00", "p", 0, 10)])
    d = c.aggregate(df, "daily")
    assert np.isnan(d.loc[0, "emission_intensity"])
    assert d.loc[0, "emission_kg"] == 20            # standby emissions still counted
    assert d.loc[0, "stopped_intervals"] == 2


def test_stopped_interval_does_not_distort_period_intensity():
    # 3 running intervals (100 -> 100) plus 1 stopped (0 -> 10): total 310? no: 100*3 prod, 300+10 emis
    df = make([("A", "2026-06-01 00:00", "p", 100, 100), ("A", "2026-06-01 02:00", "p", 100, 100),
               ("A", "2026-06-01 04:00", "p", 100, 100), ("A", "2026-06-01 06:00", "p", 0, 10)])
    d = c.aggregate(df, "daily")
    assert d.loc[0, "emission_intensity"] == pytest.approx(310 / 300)


def test_weekly_weeks_start_on_monday():
    # 2026-06-07 is a Sunday, 2026-06-08 a Monday
    df = make([("A", "2026-06-07 22:00", "p", 10, 5), ("A", "2026-06-08 00:00", "p", 10, 5)])
    w = c.aggregate(df, "weekly")
    assert list(w.period_start.dt.strftime("%Y-%m-%d")) == ["2026-06-01", "2026-06-08"]
    assert list(w.intervals) == [1, 1]


def test_monthly_groups_and_flags_partial_months():
    df = make([("A", "2026-06-30 22:00", "p", 10, 5), ("A", "2026-07-01 00:00", "p", 30, 15)])
    m = c.aggregate(df, "monthly")
    assert list(m.period_start.dt.strftime("%Y-%m")) == ["2026-06", "2026-07"]
    assert list(m.production_kg) == [10, 30]
    assert not m.complete.any()                      # one interval is far from a full month


def test_complete_flag_true_for_full_day():
    rows = [("A", f"2026-06-01 {h:02d}:00", "p", 10, 5) for h in range(0, 24, 2)]
    d = c.aggregate(make(rows), "daily")
    assert d.loc[0, "intervals"] == 12 and bool(d.loc[0, "complete"])


def test_plants_are_aggregated_separately_and_together():
    df = make([("A", "2026-06-01 00:00", "p", 100, 50), ("B", "2026-06-01 00:00", "q", 200, 400)])
    assert len(c.aggregate(df, "daily")) == 2
    total = c.aggregate(df, "daily", by_plant=False)
    assert total.loc[0, "production_kg"] == 300
    assert total.loc[0, "emission_intensity"] == pytest.approx(450 / 300)


def test_rolling_intensity_is_ratio_of_sums():
    days = pd.date_range("2026-06-01", periods=3, freq="D", tz="UTC")
    daily = pd.DataFrame({"plant_id": "A", "period_start": days,
                          "production_kg": [100, 900, 100], "emission_kg": [50, 900, 100]})
    r = c.rolling_intensity(daily, window=2)
    assert np.isnan(r.rolling_intensity.iloc[0])                       # not enough history yet
    assert r.rolling_intensity.iloc[1] == pytest.approx(950 / 1000)    # NOT mean(0.5, 1.0) = 0.75
    assert r.rolling_intensity.iloc[2] == pytest.approx(1000 / 1000)


def test_baseline_uses_first_complete_period_only():
    m = pd.DataFrame({"plant_id": "A",
                      "period_start": pd.to_datetime(["2026-06-01", "2026-07-01", "2026-08-01"], utc=True),
                      "emission_intensity": [9.0, 2.0, 3.0], "complete": [False, True, True]})
    out = c.intensity_vs_baseline(m)
    assert out.baseline_intensity.iloc[0] == 2.0                       # partial June skipped
    assert out.pct_vs_baseline.iloc[2] == pytest.approx(50.0)          # 3 vs 2 -> +50 %


def test_correlation_perfect_line_and_excludes_stopped_intervals():
    df = make([("A", "2026-06-01 00:00", "p", 100, 210), ("A", "2026-06-01 02:00", "p", 200, 410),
               ("A", "2026-06-01 04:00", "p", 300, 610), ("A", "2026-06-01 06:00", "p", 0, 500)])
    r = c.correlation(df)                                              # stopped row would break r
    assert r.loc[0, "pearson_r"] == pytest.approx(1.0)
    assert r.loc[0, "n"] == 3


def test_zscore_flags_outlier_only_within_same_product():
    # product p centres on 1.0; product q on 5.0. 5.0 is normal for q but extreme for p.
    vals = [1.0, 1.01, 0.99, 1.0, 1.02, 0.98, 1.0, 1.01, 0.99, 1.0, 3.0]
    rows = [("A", f"2026-06-01 {i:02d}:00", "p", 100, v * 100) for i, v in enumerate(vals)]
    rows += [("A", f"2026-06-02 {i:02d}:00", "q", 100, 500 + d) for i, d in enumerate([0, 1, -1, 0, 1, -1, 0, 1, -1, 0])]
    df = make(rows)
    df["emission_intensity"] = df.emission_kg / df.production_kg
    f = c.zscore_anomalies(df, threshold=3.0)
    assert f.loc[f.is_anomaly, "product_id"].eq("p").all()
    assert f.is_anomaly.sum() == 1
    assert f.loc[f.is_anomaly, "emission_intensity"].iloc[0] == pytest.approx(3.0)


def test_zscore_ignores_null_intensity():
    df = make([("A", "2026-06-01 00:00", "p", 0, 10), ("A", "2026-06-01 02:00", "p", 100, 100),
               ("A", "2026-06-01 04:00", "p", 100, 101)])
    df["emission_intensity"] = [np.nan, 1.0, 1.01]
    assert not c.zscore_anomalies(df).loc[0, "is_anomaly"]


def test_evaluate_against_events_recall_and_precision():
    ts = pd.to_datetime(["2026-06-01 00:00", "2026-06-01 02:00", "2026-06-01 04:00"], utc=True)
    flagged = pd.DataFrame({"plant_id": "A", "timestamp": ts, "is_anomaly": [True, False, True]})
    events = pd.DataFrame({"plant_id": ["A", "A"], "event_type": "emission_spike",
                           "start": ["2026-06-01 00:00", "2026-06-01 02:00"],
                           "end": ["2026-06-01 00:00", "2026-06-01 02:00"]})
    r = c.evaluate_against_events(flagged, events)
    assert r["recall"] == 0.5                      # one of two events found
    assert r["precision"] == 0.5                   # one of two flags was inside an event


def test_invalid_period_rejected():
    with pytest.raises(ValueError):
        c.aggregate(make([("A", "2026-06-01 00:00", "p", 1, 1)]), "yearly")


def test_mix_adjusted_removes_product_mix_effect():
    # Product p always has intensity 1, q always 3 - NO real efficiency change.
    # June mix 50/50 (raw 2.0), July mix 75/25 (raw 1.5). Overall weights: p 400/600=2/3, q 1/3.
    rows = [("A", "2026-06-01 00:00", "p", 100, 100), ("A", "2026-06-01 02:00", "q", 100, 300),
            ("A", "2026-07-01 00:00", "p", 300, 300), ("A", "2026-07-01 02:00", "q", 100, 300)]
    out = c.mix_adjusted_intensity(make(rows), "monthly").sort_values("period_start")
    assert list(out.emission_intensity) == pytest.approx([2.0, 1.5])            # raw moves 25 %
    assert list(out.mix_adjusted_intensity) == pytest.approx([5 / 3, 5 / 3])    # adjusted is flat
    assert list(out.products_present) == [2, 2]


def test_mix_adjusted_renormalises_when_product_missing():
    rows = [("A", "2026-06-01 00:00", "p", 100, 100), ("A", "2026-06-01 02:00", "q", 100, 300),
            ("A", "2026-07-01 00:00", "p", 100, 100)]               # July: only p
    out = c.mix_adjusted_intensity(make(rows), "monthly").sort_values("period_start")
    assert out.mix_adjusted_intensity.iloc[1] == pytest.approx(1.0)  # only p's intensity
    assert out.products_present.iloc[1] == 1


def test_stress_test_big_spikes_detected_small_ones_harder():
    rng = np.random.default_rng(1)
    n = 600
    ts = pd.date_range("2026-06-01", periods=n, freq="2h", tz="UTC")
    prod = 1000 + rng.normal(0, 5, n)
    df = pd.DataFrame({"reading_id": [f"A-{i}" for i in range(n)], "plant_id": "A", "timestamp": ts,
                       "product_id": "p", "production_kg": prod, "emission_kg": prod * (1 + rng.normal(0, 0.015, n))})
    df["emission_intensity"] = df.emission_kg / df.production_kg
    res = c.stress_test_detector(df, magnitudes=(1.02, 2.0), thresholds=(3.0,), n_events=10, seed=3)
    small = res[res.magnitude == 1.02].recall.iloc[0]
    big = res[res.magnitude == 2.0].recall.iloc[0]
    assert big == 1.0 and small < big
