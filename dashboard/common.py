"""Shared helpers for the dashboard: data loading, sidebar filters, colours."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import pandas as pd
import streamlit as st

from analytics import calculations as c
from analytics.queries import get_driver, get_plants, get_readings

DATA = ROOT / "data"
PALETTE = ["#2563eb", "#f97316", "#16a34a", "#dc2626", "#9333ea"]


# --------------------------------------------------------------------------- data
def _from_csv():
    df = pd.read_csv(DATA / "generated_production_emissions.csv")
    units = pd.read_csv(DATA / "reference_plants_units_products.csv")
    prods = pd.read_csv(DATA / "reference_products.csv")
    plants = (units.groupby("plant_id")
              .agg(plant_name=("plant_name", "first"), industry=("industry", "first"),
                   capacity_kg_per_interval=("capacity_kg_per_interval", "first"),
                   units=("unit_name", list))
              .join(prods.groupby("plant_id").agg(products=("product_name", list)))
              .reset_index())
    return df, plants


def _credentials():
    """Streamlit Cloud secrets ([neo4j] table); otherwise None -> env vars / .env."""
    try:
        s = st.secrets["neo4j"]
        return s["uri"], s["username"], s["password"], s.get("database")
    except Exception:
        return None, None, None, None


@st.cache_data(ttl=3600, show_spinner="Loading data...")
def get_data():
    """Read from AuraDB; fall back to the bundled CSV so the demo never shows an error page."""
    note = ""
    try:
        uri, user, pwd, db = _credentials()
        driver = get_driver(uri, user, pwd)
        try:
            df = get_readings(driver, database=db)
            plants = get_plants(driver, database=db)
        finally:
            driver.close()
        if df.empty:
            raise RuntimeError("database returned no readings")
        source = "AuraDB (live graph)"
    except Exception as e:
        df, plants = _from_csv()
        source = "CSV snapshot"
        note = f"AuraDB not reachable ({type(e).__name__}); showing the bundled CSV copy of the same data."

    df = c.prepare(df)
    products = pd.read_csv(DATA / "reference_products.csv")
    df["product_name"] = df["product_id"].map(dict(zip(products.product_id, products.product_name)))
    names = dict(zip(plants.plant_id, plants.plant_name))
    industries = dict(zip(plants.plant_id, plants.industry))
    colors = {names[p]: PALETTE[i % len(PALETTE)] for i, p in enumerate(sorted(names))}
    return {"df": df, "plants": plants, "names": names, "industries": industries,
            "colors": colors, "source": source, "note": note}


@st.cache_data(show_spinner="Running stress test...")
def run_stress_test(df, events):
    return c.stress_test_detector(df, exclude_events=events)


def load_events():
    p = DATA / "ground_truth_events.csv"
    return pd.read_csv(p) if p.exists() else None


# ------------------------------------------------------------------------ filters
def render_sidebar(data):
    df, names, ind = data["df"], data["names"], data["industries"]
    with st.sidebar:
        st.header("Filters")
        st.multiselect("Plants", options=sorted(names), default=sorted(names), key="sel_plants",
                       format_func=lambda p: f"{names[p]} · {ind[p]}")
        lo, hi = df["timestamp"].min().date(), df["timestamp"].max().date()
        st.date_input("Date range (UTC)", value=(lo, hi), min_value=lo, max_value=hi, key="date_range")
        if st.button("Reload data", help="Clear the 1-hour cache and re-query the database"):
            st.cache_data.clear()
            st.rerun()
        st.divider()
        st.caption(f"Source: **{data['source']}**")
        st.caption("All data is **synthetic** and illustrative. It does not describe any real facility.")


def filtered():
    data = get_data()
    df = data["df"]
    sel = st.session_state.get("sel_plants") or sorted(data["names"])
    rng = st.session_state.get("date_range")
    lo, hi = df["timestamp"].min(), df["timestamp"].max() + pd.Timedelta(seconds=1)
    if isinstance(rng, (tuple, list)) and len(rng) == 2:
        lo = pd.Timestamp(rng[0], tz="UTC")
        hi = pd.Timestamp(rng[1], tz="UTC") + pd.Timedelta(days=1)
    return df[df["plant_id"].isin(sel) & (df["timestamp"] >= lo) & (df["timestamp"] < hi)].copy()


def with_names(frame, data):
    return frame.assign(plant_name=frame["plant_id"].map(data["names"]))


def banner(data):
    if data["note"]:
        st.warning(data["note"])


def intensity_help():
    st.caption("Emission intensity = total emissions ÷ total production for the period "
               "(kg CO₂e per kg of product). It is calculated from totals, never by averaging "
               "interval ratios, and is blank when a plant produced nothing.")
