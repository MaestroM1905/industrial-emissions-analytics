"""
Print a headline summary. Default source is the CSV; use --source db for AuraDB.

    python -m analytics.summary
    python -m analytics.summary --source db
"""
import argparse

import pandas as pd

from analytics import calculations as c
from analytics.queries import ROOT

pd.set_option("display.width", 140)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", choices=["csv", "db"], default="csv")
    a = ap.parse_args()

    if a.source == "db":
        from analytics.queries import get_driver, get_readings
        df = get_readings(get_driver())
    else:
        df = pd.read_csv(ROOT / "data" / "generated_production_emissions.csv")
    events = pd.read_csv(ROOT / "data" / "ground_truth_events.csv")

    names = df.drop_duplicates("plant_id").set_index("plant_id")["plant_name"]
    m = c.aggregate(df, "monthly")

    print("== Whole-period totals (tonnes) and intensity ==")
    t = df.groupby("plant_id")[["production_kg", "emission_kg"]].sum() / 1000
    t["intensity_kg_per_kg"] = t.emission_kg / t.production_kg
    t.insert(0, "plant", names)
    print(t.round(3).to_string())

    print("\n== Monthly intensity, % change vs first complete month ==")
    idx = c.intensity_vs_baseline(m)
    idx = idx[idx.complete].assign(month=lambda d: d.period_start.dt.strftime("%Y-%m"))
    piv = idx.pivot(index="plant_id", columns="month", values="pct_vs_baseline")
    piv.insert(0, "plant", names)
    print(piv.round(1).to_string())

    print("\n== Correlation: production vs emissions (running intervals) ==")
    print(c.correlation(df)[["plant_id", "pearson_r", "n"]].round(3).to_string(index=False))

    f = c.zscore_anomalies(df, threshold=3.0)
    print("\n== Z-score anomalies (|z| > 3, per plant+product) ==")
    print(f[f.is_anomaly].groupby("plant_id").size().rename("flagged").to_string())
    print("Against ground truth:", {k: round(v, 3) if isinstance(v, float) else v
                                    for k, v in c.evaluate_against_events(f, events).items()})


if __name__ == "__main__":
    main()
