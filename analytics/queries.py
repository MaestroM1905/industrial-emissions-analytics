"""
Read-only database access for the dashboard and analytics.

Returns pandas DataFrames in the same column layout as the CSV, so everything in
calculations.py works identically on database data and on the CSV.

Credentials: environment variables / .env (local) - on Streamlit Cloud pass them
from st.secrets into get_driver(uri, user, password).
"""
import os
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent

READINGS_QUERY = """
MATCH (p:Plant)-[:HAS_READING]->(r:ProductionReading)-[:OF_PRODUCT]->(pr:Product)
WHERE ($plants IS NULL OR p.plant_id IN $plants)
  AND ($start IS NULL OR r.timestamp >= datetime($start))
  AND ($end   IS NULL OR r.timestamp <  datetime($end))
RETURN r.reading_id AS reading_id, p.plant_id AS plant_id, p.name AS plant_name,
       r.timestamp AS timestamp, pr.product_id AS product_id,
       r.production_kg AS production_kg, r.emission_kg AS emission_kg,
       r.emission_intensity AS emission_intensity,
       r.process_temp_c AS process_temp_c,
       r.capacity_utilization_pct AS capacity_utilization_pct
ORDER BY p.plant_id, r.timestamp
"""

PLANTS_QUERY = """
MATCH (p:Plant)
OPTIONAL MATCH (p)-[:HAS_UNIT]->(u:ProductionUnit)
OPTIONAL MATCH (p)-[:PRODUCES]->(pr:Product)
RETURN p.plant_id AS plant_id, p.name AS plant_name, p.industry AS industry,
       p.capacity_kg_per_interval AS capacity_kg_per_interval,
       collect(DISTINCT u.name) AS units, collect(DISTINCT pr.name) AS products
ORDER BY p.plant_id
"""


def _load_env():
    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
        load_dotenv(ROOT / "database" / ".env")
    except ImportError:
        pass


def get_database(database=None):
    """Database name: argument, else NEO4J_DATABASE from env/.env, else 'neo4j'.
    (Newer AuraDB instances name the database after the instance ID, not 'neo4j'.)"""
    if database:
        return database
    _load_env()
    return os.getenv("NEO4J_DATABASE") or "neo4j"


def get_driver(uri=None, user=None, password=None):
    """Create a driver from arguments, or from env vars / .env."""
    from neo4j import GraphDatabase
    if not (uri and user and password):
        _load_env()
        uri, user, password = (os.getenv("NEO4J_URI"), os.getenv("NEO4J_USERNAME"),
                               os.getenv("NEO4J_PASSWORD"))
    if not (uri and user and password):
        raise RuntimeError("Missing NEO4J_URI / NEO4J_USERNAME / NEO4J_PASSWORD")
    return GraphDatabase.driver(uri, auth=(user, password))


def get_readings(driver, plants=None, start=None, end=None, database=None) -> pd.DataFrame:
    """Readings for the given plants and [start, end) ISO-8601 range (all if None)."""
    with driver.session(database=get_database(database)) as s:
        rows = s.run(READINGS_QUERY, plants=plants, start=start, end=end).data()
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["timestamp"] = pd.to_datetime([t.to_native() for t in df["timestamp"]], utc=True)
    return df


def get_plants(driver, database=None) -> pd.DataFrame:
    with driver.session(database=get_database(database)) as s:
        return pd.DataFrame(s.run(PLANTS_QUERY).data())
