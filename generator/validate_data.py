"""
Validate the generated dataset before ingestion (Phase 1, step 12 of the spec).

Checks: schema, nulls, duplicate keys, timestamp continuity per plant,
plausible ranges, unit/arithmetic consistency, zero-production handling,
and that every product belongs to its plant.

Usage:  python validate_data.py [--data ../data]
Exit code 0 = all checks passed, 1 = at least one failure.
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd

EXPECTED_COLS = ["reading_id", "plant_id", "plant_name", "timestamp", "product_id",
                 "production_kg", "emission_kg", "emission_intensity",
                 "process_temp_c", "capacity_utilization_pct"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(Path(__file__).resolve().parent.parent / "data"))
    ap.add_argument("--plants", type=int, default=5)
    ap.add_argument("--days", type=int, default=181)
    a = ap.parse_args()
    d = Path(a.data)

    df = pd.read_csv(d / "generated_production_emissions.csv")
    ref = pd.read_csv(d / "reference_plants_units_products.csv")
    prods = pd.read_csv(d / "reference_products.csv")
    failures = []

    def check(name, ok, detail=""):
        print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))
        if not ok:
            failures.append(name)

    check("schema matches", list(df.columns) == EXPECTED_COLS)

    required = [c for c in EXPECTED_COLS if c != "emission_intensity"]
    check("no nulls in required fields", int(df[required].isna().sum().sum()) == 0)

    check("reading_id unique", df.reading_id.is_unique)

    expected_n = a.plants * a.days * 12
    check("record count", len(df) == expected_n, f"{len(df):,} vs expected {expected_n:,}")

    df["ts"] = pd.to_datetime(df.timestamp, utc=True)
    ok = True
    for pid, g in df.groupby("plant_id"):
        diffs = g.sort_values("ts").ts.diff().dropna()
        if not (diffs == pd.Timedelta(hours=2)).all() or len(g) != a.days * 12:
            ok = False
            print(f"    continuity problem in {pid}")
    check("2-hour timestamp continuity, no gaps/duplicates per plant", ok)

    check("reading_id matches plant_id + timestamp",
          (df.reading_id == df.plant_id + "-" + df.ts.dt.strftime("%Y%m%dT%H%M")).all())

    check("production_kg >= 0", (df.production_kg >= 0).all())
    check("emission_kg > 0 (standby emissions while stopped)", (df.emission_kg > 0).all())

    cap = df.plant_id.map(ref.groupby("plant_id").capacity_kg_per_interval.first())
    check("production within 0-110% of capacity", (df.production_kg <= cap * 1.10).all())
    check("utilisation % consistent with production/capacity",
          np.allclose(df.capacity_utilization_pct, df.production_kg / cap * 100, atol=0.06))

    running = df[df.production_kg > 0]
    check("intensity = emission / production (running intervals)",
          np.allclose(running.emission_intensity, running.emission_kg / running.production_kg,
                      rtol=1e-4),
          "tolerance 0.01%")
    stopped = df[df.production_kg == 0]
    check("intensity blank where production is zero", stopped.emission_intensity.isna().all(),
          f"{len(stopped)} zero-production intervals")
    check("intensity plausible (0.05 - 40 kg/kg, wide because industries differ)",
          running.emission_intensity.between(0.05, 40.0).all(),
          f"min {running.emission_intensity.min():.3f}, max {running.emission_intensity.max():.3f}")

    valid = set(zip(prods.plant_id, prods.product_id))
    check("every product belongs to its plant",
          all(k in valid for k in zip(df.plant_id, df.product_id)))

    print("\nPer-plant summary (daily mean, tonnes):")
    s = df.groupby("plant_name").agg(
        prod_t=("production_kg", lambda x: x.sum() / 1000 / a.days),
        emis_t=("emission_kg", lambda x: x.sum() / 1000 / a.days),
        stopped=("production_kg", lambda x: int((x == 0).sum())))
    s["intensity"] = s.emis_t / s.prod_t
    print(s.round(2).to_string())

    print(f"\n{'ALL CHECKS PASSED' if not failures else 'FAILED: ' + ', '.join(failures)}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
