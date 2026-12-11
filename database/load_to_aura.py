"""
Load the generated dataset into Neo4j AuraDB (Python reference loader).

  1. applies schema.cypher (constraints + indexes)
  2. loads Plant / ProductionUnit / Product reference nodes and relationships
  3. loads ProductionReading nodes in batched UNWIND transactions
  4. writes an ingestion log (database/ingestion_log.csv)

Idempotent: every write is a MERGE on a unique id, so re-running (or retrying a
failed run) never creates duplicates.

Credentials come from environment variables or a local .env file (never commit it):
    NEO4J_URI=neo4j+s://xxxxxxxx.databases.neo4j.io
    NEO4J_USERNAME=neo4j            (AuraDB Free uses 'neo4j')
    NEO4J_PASSWORD=...
    NEO4J_DATABASE=neo4j            (optional)

Usage:
    python load_to_aura.py --dry-run          # no DB needed: validates + builds batches
    python load_to_aura.py                    # load everything
    python load_to_aura.py --batch-size 500
    python load_to_aura.py --reset            # DELETE ALL data first (asks to confirm)
"""
import argparse
import csv
import math
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
DATA = HERE.parent / "data"

READING_COLS = ["reading_id", "plant_id", "timestamp", "product_id", "production_kg",
                "emission_kg", "emission_intensity", "process_temp_c",
                "capacity_utilization_pct"]

Q_PLANTS = """
UNWIND $rows AS row
MERGE (p:Plant {plant_id: row.plant_id})
SET p.name = row.plant_name,
    p.industry = row.industry,
    p.capacity_kg_per_interval = row.capacity_kg_per_interval
"""

Q_UNITS = """
UNWIND $rows AS row
MATCH (p:Plant {plant_id: row.plant_id})
MERGE (u:ProductionUnit {unit_id: row.unit_id})
SET u.name = row.unit_name
MERGE (p)-[:HAS_UNIT]->(u)
"""

Q_PRODUCTS = """
UNWIND $rows AS row
MATCH (p:Plant {plant_id: row.plant_id})
MERGE (pr:Product {product_id: row.product_id})
SET pr.name = row.product_name
MERGE (p)-[:PRODUCES]->(pr)
"""

# emission_intensity is null when production is zero; SET to null removes the property
Q_READINGS = """
UNWIND $rows AS row
MATCH (p:Plant {plant_id: row.plant_id})
MATCH (pr:Product {product_id: row.product_id})
MERGE (r:ProductionReading {reading_id: row.reading_id})
SET r.plant_id = row.plant_id,
    r.timestamp = datetime(row.timestamp),
    r.production_kg = row.production_kg,
    r.emission_kg = row.emission_kg,
    r.emission_intensity = row.emission_intensity,
    r.process_temp_c = row.process_temp_c,
    r.capacity_utilization_pct = row.capacity_utilization_pct
MERGE (p)-[:HAS_READING]->(r)
MERGE (r)-[:OF_PRODUCT]->(pr)
"""


def clean(v):
    """Convert pandas/numpy values to plain Python; NaN -> None (driver would send float NaN)."""
    if v is None:
        return None
    if isinstance(v, float) and math.isnan(v):
        return None
    return v.item() if hasattr(v, "item") else v


def records(df, cols=None):
    cols = cols or list(df.columns)
    return [{c: clean(v) for c, v in zip(cols, row)}
            for row in df[cols].itertuples(index=False, name=None)]


def read_schema(path):
    text = "\n".join(l for l in path.read_text(encoding="utf8").splitlines()
                     if not l.strip().startswith("//"))
    return [s.strip() for s in text.split(";") if s.strip()]


def load_inputs():
    readings = pd.read_csv(DATA / "generated_production_emissions.csv")
    units = pd.read_csv(DATA / "reference_plants_units_products.csv")
    products = pd.read_csv(DATA / "reference_products.csv")
    # reference tables carry plant_name/industry/capacity on every unit row
    plants = units[["plant_id", "plant_name", "industry",
                    "capacity_kg_per_interval"]].drop_duplicates("plant_id")
    return readings, plants, units, products


def preflight(readings, plants, units, products):
    """Cheap sanity checks before touching the database."""
    problems = []
    if not readings.reading_id.is_unique:
        problems.append("duplicate reading_id values")
    if readings[[c for c in READING_COLS if c != "emission_intensity"]].isna().any().any():
        problems.append("nulls in required reading fields")
    if not set(readings.plant_id) <= set(plants.plant_id):
        problems.append("readings reference unknown plant_id")
    if not set(zip(readings.plant_id, readings.product_id)) <= set(zip(products.plant_id, products.product_id)):
        problems.append("readings reference a product not produced by that plant")
    return problems


def batches(rows, n):
    for i in range(0, len(rows), n):
        yield rows[i:i + n]


def connect():
    try:
        from dotenv import load_dotenv
        load_dotenv(HERE / ".env")
        load_dotenv(HERE.parent / ".env")
    except ImportError:
        pass
    from neo4j import GraphDatabase
    uri, user, pwd = (os.getenv("NEO4J_URI"), os.getenv("NEO4J_USERNAME"),
                      os.getenv("NEO4J_PASSWORD"))
    if not (uri and user and pwd):
        sys.exit("Missing NEO4J_URI / NEO4J_USERNAME / NEO4J_PASSWORD "
                 "(set env vars or create a .env file; see .env.example).")
    driver = GraphDatabase.driver(uri, auth=(user, pwd))
    driver.verify_connectivity()
    return driver, os.getenv("NEO4J_DATABASE", "neo4j")


def run_write(session, query, rows):
    # execute_write automatically retries transient failures (leader switch, deadlock, ...)
    def work(tx):
        return tx.run(query, rows=rows).consume().counters
    return session.execute_write(work)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--batch-size", type=int, default=1000)
    ap.add_argument("--dry-run", action="store_true", help="validate and build batches, no DB connection")
    ap.add_argument("--reset", action="store_true", help="delete ALL nodes and relationships first")
    a = ap.parse_args()

    readings, plants, units, products = load_inputs()
    problems = preflight(readings, plants, units, products)
    if problems:
        sys.exit("Preflight failed: " + "; ".join(problems))

    plant_rows = records(plants)
    unit_rows = records(units, ["plant_id", "unit_id", "unit_name"])
    product_rows = records(products)
    reading_rows = records(readings, READING_COLS)
    n_batches = math.ceil(len(reading_rows) / a.batch_size)

    print(f"Prepared {len(plant_rows)} plants, {len(unit_rows)} units, {len(product_rows)} "
          f"plant-product links, {len(reading_rows):,} readings in {n_batches} batch(es) "
          f"of up to {a.batch_size}.")
    nulls = sum(r["emission_intensity"] is None for r in reading_rows)
    print(f"Readings with null intensity (zero production): {nulls}")

    if a.dry_run:
        print("Dry run complete - nothing was written.")
        return

    driver, database = connect()
    log_path = HERE / "ingestion_log.csv"
    started = time.time()
    with driver, driver.session(database=database) as session, \
            open(log_path, "w", newline="", encoding="utf8") as lf:
        log = csv.writer(lf)
        log.writerow(["utc_time", "step", "batch", "rows", "status", "detail"])

        def logged(step, batch_no, rows, query):
            t = datetime.now(timezone.utc).isoformat(timespec="seconds")
            try:
                c = run_write(session, query, rows)
                log.writerow([t, step, batch_no, len(rows), "ok",
                              f"+{c.nodes_created} nodes, +{c.relationships_created} rels"])
                return True
            except Exception as e:  # keep going so one bad batch is visible, not fatal
                log.writerow([t, step, batch_no, len(rows), "FAILED", repr(e)[:300]])
                print(f"  ! {step} batch {batch_no} failed: {e}")
                return False

        if a.reset:
            if input("This DELETES ALL data in the database. Type 'yes' to continue: ") != "yes":
                sys.exit("Aborted.")
            session.run("MATCH (n) DETACH DELETE n").consume()
            print("Database cleared.")

        for stmt in read_schema(HERE / "schema.cypher"):
            session.run(stmt).consume()
        print("Schema applied (constraints + indexes).")

        ok = True
        ok &= logged("plants", 1, plant_rows, Q_PLANTS)
        ok &= logged("units", 1, unit_rows, Q_UNITS)
        ok &= logged("products", 1, product_rows, Q_PRODUCTS)
        print("Reference nodes loaded.")

        failed = 0
        for i, chunk in enumerate(batches(reading_rows, a.batch_size), 1):
            if not logged("readings", i, chunk, Q_READINGS):
                failed += 1
            if i % 5 == 0 or i == n_batches:
                print(f"  readings batch {i}/{n_batches}")

    secs = time.time() - started
    print(f"Done in {secs:.1f}s. Failed batches: {failed}. Log: {log_path}")
    print("Next: python verify_load.py")
    sys.exit(0 if ok and failed == 0 else 1)


if __name__ == "__main__":
    main()
