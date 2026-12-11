"""
Synthetic data generator - Industrial Production & Emissions Analytics Platform.

Produces, for five simulated plants (Mistral, Monsoon, Sirocco, Zephyr, Chinook):
  data/generated_production_emissions.csv   one row per plant per 2-hour interval
  data/reference_plants_units_products.csv  plant / unit reference (graph seed)
  data/reference_products.csv               plant / product reference (graph seed)
  data/ground_truth_events.csv              injected anomalies, downtime, drift
                                            (for testing detectors; NOT for ingestion)

All figures are synthetic and illustrative, not calibrated to any real facility.
Timestamps are UTC and mark the START of each 2-hour interval.
Production and emissions are interval totals (kg per 2 h), so they are summed
when aggregated; emission intensity = emission_kg / production_kg (kg CO2e per kg).

Usage:
    python generate_data.py                       # defaults: 181 days from 2026-06-01, seed 42
    python generate_data.py --start 2026-06-01 --days 181 --seed 42 --outdir ../data
"""
import argparse
from pathlib import Path

import numpy as np
import pandas as pd

INTERVAL_H = 2
READINGS_PER_DAY = 24 // INTERVAL_H  # 12

# ---------------------------------------------------------------------------
# Plant definitions (illustrative values)
# capacity_kg: maximum output per 2-hour interval
# fixed_kg:    emissions per interval while running, independent of output
# products:    product_id -> (name, variable emission factor kg CO2e per kg)
# ---------------------------------------------------------------------------
PLANTS = {
    "MIS": dict(
        name="Mistral", industry="Tyres", capacity_kg=60_000, fixed_kg=3_500,
        base_temp=170.0, temp_sd=3.0, drift_pct=0.0,
        products={"P-TYR-PCR": ("Passenger Car Radial Tyre", 0.95),
                  "P-TYR-TBR": ("Truck & Bus Radial Tyre", 1.10)},
        units=["Mixing", "Tyre Building", "Curing Press"],
    ),
    "MON": dict(
        name="Monsoon", industry="Fertilizer", capacity_kg=300_000, fixed_kg=18_000,
        base_temp=190.0, temp_sd=4.0, drift_pct=0.0,
        products={"P-FRT-URE": ("Urea", 0.90),
                  "P-FRT-DAP": ("Diammonium Phosphate (DAP)", 0.65)},
        units=["Ammonia Synthesis", "Urea Reactor", "Granulation"],
    ),
    "SIR": dict(
        name="Sirocco", industry="Aluminium", capacity_kg=110_000, fixed_kg=45_000,
        base_temp=960.0, temp_sd=5.0, drift_pct=8.0,   # gradual efficiency loss
        products={"P-ALU-ING": ("Primary Aluminium Ingot", 11.0),
                  "P-ALU-BIL": ("Extrusion Billet", 11.8)},
        units=["Potline (Electrolysis)", "Anode Plant", "Casthouse"],
    ),
    "ZEP": dict(
        name="Zephyr", industry="Textiles", capacity_kg=25_000, fixed_kg=2_500,
        base_temp=95.0, temp_sd=2.0, drift_pct=0.0,
        products={"P-TXT-YRN": ("Cotton Yarn", 1.60),
                  "P-TXT-FAB": ("Dyed Woven Fabric", 3.20)},
        units=["Spinning", "Weaving", "Dyeing & Finishing"],
    ),
    "CHI": dict(
        name="Chinook", industry="Refining", capacity_kg=1_500_000, fixed_kg=90_000,
        base_temp=370.0, temp_sd=4.0, drift_pct=0.0,
        products={"P-REF-DSL": ("Diesel (ULSD)", 0.22),
                  "P-REF-GSL": ("Gasoline", 0.26)},
        units=["Crude Distillation", "Fluid Catalytic Cracker", "Hydrotreater"],
    ),
}


def ar1(rng, n, phi, sd):
    """Zero-mean AR(1) noise: smooth, autocorrelated variation."""
    e = rng.normal(0, sd, n)
    x = np.zeros(n)
    for i in range(1, n):
        x[i] = phi * x[i - 1] + e[i]
    return x


def generate_plant(plant_id, cfg, ts, rng, events):
    n = len(ts)
    hours = ts.hour.to_numpy()
    dow = ts.dayofweek.to_numpy()
    doy = np.arange(n) / READINGS_PER_DAY

    # --- product campaigns: switch product every 3-10 days -----------------
    pids = list(cfg["products"].keys())
    product = np.empty(n, dtype=object)
    i, cur = 0, rng.integers(len(pids))
    while i < n:
        span = int(rng.integers(3, 11)) * READINGS_PER_DAY
        product[i:i + span] = pids[cur]
        i += span
        cur = (cur + 1) % len(pids)

    # --- load profile (utilisation of capacity) ----------------------------
    util = 0.86 + ar1(rng, n, 0.9, 0.012)
    util += np.where((hours >= 22) | (hours < 6), -0.03, 0.0)      # quieter nights
    util += np.where(dow == 6, -0.07, 0.0)                         # Sunday dip
    util += 0.02 * np.sin(2 * np.pi * doy / 90)                    # slow demand cycle
    util = np.clip(util, 0.55, 0.98)

    # --- downtime: planned maintenance + random trips ----------------------
    running = np.ones(n, dtype=bool)
    for _ in range(int(rng.integers(1, 3))):                       # 1-2 planned outages
        dur = int(rng.integers(12, 37))                            # 24-72 h
        start = int(rng.integers(READINGS_PER_DAY * 10, n - dur - 1))
        running[start:start + dur] = False
        events.append((plant_id, ts[start], ts[start + dur - 1], "planned_downtime", ""))
    for s in np.flatnonzero(rng.random(n) < 0.0012):               # short trips
        dur = int(rng.integers(1, 4))
        running[s:s + dur] = False
        events.append((plant_id, ts[s], ts[min(s + dur, n) - 1], "trip", ""))

    # --- production --------------------------------------------------------
    prod = cfg["capacity_kg"] * util * (1 + rng.normal(0, 0.012, n))
    prod = np.where(running, prod, 0.0)

    # --- emissions: fixed (while running) + variable * output ---------------
    ef = np.array([cfg["products"][p][1] for p in product])
    drift = 1 + (cfg["drift_pct"] / 100) * (np.arange(n) / n)      # linear creep
    if cfg["drift_pct"]:
        events.append((plant_id, ts[0], ts[-1], "efficiency_drift",
                       f"+{cfg['drift_pct']}% emission factor over period"))
    noise = 1 + rng.normal(0, 0.015, n)
    idle = 0.03 * cfg["fixed_kg"]                                  # standby emissions
    emis = np.where(running, cfg["fixed_kg"] + ef * prod * drift, idle) * noise

    # --- injected emission spikes (anomalies with known ground truth) -------
    n_spikes = int(rng.integers(5, 9))
    for s in rng.choice(np.flatnonzero(running), n_spikes, replace=False):
        dur = int(rng.integers(1, 4))
        mult = float(rng.uniform(1.5, 2.2))
        emis[s:s + dur] *= mult
        events.append((plant_id, ts[s], ts[min(s + dur, n) - 1],
                       "emission_spike", f"x{mult:.2f}"))

    # --- process temperature ----------------------------------------------
    temp = (cfg["base_temp"] + (util - 0.86) * cfg["temp_sd"] * 8
            + rng.normal(0, cfg["temp_sd"], n))
    temp = np.where(running, temp, cfg["base_temp"] * 0.35 + rng.normal(0, cfg["temp_sd"], n))

    prod = np.round(prod, 1)
    emis = np.round(emis, 1)
    with np.errstate(divide="ignore", invalid="ignore"):
        intensity = np.where(prod > 0, np.round(emis / prod, 5), np.nan)

    return pd.DataFrame({
        "reading_id": [f"{plant_id}-{t:%Y%m%dT%H%M}" for t in ts],
        "plant_id": plant_id,
        "plant_name": cfg["name"],
        "timestamp": [f"{t:%Y-%m-%dT%H:%M:%SZ}" for t in ts],
        "product_id": product,
        "production_kg": prod,
        "emission_kg": emis,
        "emission_intensity": intensity,
        "process_temp_c": np.round(temp, 1),
        "capacity_utilization_pct": np.round(prod / cfg["capacity_kg"] * 100, 1),
    })


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", default="2026-06-01", help="first day (UTC), YYYY-MM-DD")
    ap.add_argument("--days", type=int, default=181, help="number of days (181 -> 10,860 readings)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--outdir", default=str(Path(__file__).resolve().parent.parent / "data"))
    a = ap.parse_args()

    out = Path(a.outdir)
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(a.seed)
    ts = pd.date_range(a.start, periods=a.days * READINGS_PER_DAY, freq=f"{INTERVAL_H}h")

    events, frames = [], []
    for pid, cfg in PLANTS.items():
        frames.append(generate_plant(pid, cfg, ts, rng, events))
    df = pd.concat(frames, ignore_index=True)
    df.to_csv(out / "generated_production_emissions.csv", index=False)

    ref = [dict(plant_id=pid, plant_name=c["name"], industry=c["industry"],
                unit_id=f"{pid}-U{k + 1}", unit_name=u,
                capacity_kg_per_interval=c["capacity_kg"])
           for pid, c in PLANTS.items() for k, u in enumerate(c["units"])]
    pd.DataFrame(ref).to_csv(out / "reference_plants_units_products.csv", index=False)
    prods = [dict(plant_id=pid, product_id=p, product_name=v[0])
             for pid, c in PLANTS.items() for p, v in c["products"].items()]
    pd.DataFrame(prods).to_csv(out / "reference_products.csv", index=False)

    ev = pd.DataFrame(events, columns=["plant_id", "start", "end", "event_type", "detail"])
    ev.sort_values(["plant_id", "start"]).to_csv(out / "ground_truth_events.csv", index=False)

    print(f"Wrote {len(df):,} readings ({df.plant_id.nunique()} plants x {len(ts):,} intervals) to {out}")
    print(f"Injected events: {ev.event_type.value_counts().to_dict()}")


if __name__ == "__main__":
    main()
