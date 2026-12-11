"""
Verify what is in AuraDB against the source CSV (spec Phase 7, steps 38-40).

Independent reference values are calculated from the CSV with pandas and compared
with the same quantities calculated by Cypher in the database.

Usage:  python verify_load.py
Exit code 0 = all checks passed.
"""
import sys

import pandas as pd

from load_to_aura import DATA, connect


def main():
    csv = pd.read_csv(DATA / "generated_production_emissions.csv")
    units = pd.read_csv(DATA / "reference_plants_units_products.csv")
    products = pd.read_csv(DATA / "reference_products.csv")
    driver, database = connect()
    failures = []

    def check(name, ok, detail=""):
        print(f"[{'PASS' if ok else 'FAIL'}] {name}" + (f"  ({detail})" if detail else ""))
        if not ok:
            failures.append(name)

    with driver, driver.session(database=database) as s:
        def one(q):
            return s.run(q).single()[0]

        # --- node and relationship counts -------------------------------------
        exp = {"Plant": csv.plant_id.nunique(), "ProductionUnit": len(units),
               "Product": len(products), "ProductionReading": len(csv)}
        for label, n in exp.items():
            got = one(f"MATCH (n:{label}) RETURN count(n)")
            check(f"{label} count", got == n, f"{got:,} vs {n:,}")

        exp_rel = {"HAS_UNIT": len(units), "PRODUCES": len(products),
                   "HAS_READING": len(csv), "OF_PRODUCT": len(csv)}
        for rel, n in exp_rel.items():
            got = one(f"MATCH ()-[r:{rel}]->() RETURN count(r)")
            check(f"{rel} relationship count", got == n, f"{got:,} vs {n:,}")

        # --- integrity -----------------------------------------------------------
        check("no readings without a plant",
              one("MATCH (r:ProductionReading) WHERE NOT ()-[:HAS_READING]->(r) RETURN count(r)") == 0)
        check("no readings without a product",
              one("MATCH (r:ProductionReading) WHERE NOT (r)-[:OF_PRODUCT]->() RETURN count(r)") == 0)
        check("readings only link to products their plant produces",
              one("""MATCH (p:Plant)-[:HAS_READING]->(r)-[:OF_PRODUCT]->(pr)
                     WHERE NOT (p)-[:PRODUCES]->(pr) RETURN count(r)""") == 0)

        # --- time coverage ---------------------------------------------------------
        t = s.run("MATCH (r:ProductionReading) RETURN min(r.timestamp) AS a, max(r.timestamp) AS b").single()
        lo = pd.Timestamp(csv.timestamp.min()).tz_convert("UTC") if pd.Timestamp(csv.timestamp.min()).tzinfo \
            else pd.Timestamp(csv.timestamp.min(), tz="UTC")
        hi = pd.Timestamp(csv.timestamp.max(), tz="UTC") if pd.Timestamp(csv.timestamp.max()).tzinfo is None \
            else pd.Timestamp(csv.timestamp.max()).tz_convert("UTC")
        check("first / last timestamp",
              pd.Timestamp(t["a"].to_native()) == lo and pd.Timestamp(t["b"].to_native()) == hi,
              f"{t['a']} .. {t['b']}")

        # --- KPI cross-check: totals per plant, DB vs CSV ----------------------------
        db = pd.DataFrame(s.run("""
            MATCH (p:Plant)-[:HAS_READING]->(r)
            RETURN p.plant_id AS plant_id, count(r) AS n,
                   sum(r.production_kg) AS prod, sum(r.emission_kg) AS emis
        """).data()).set_index("plant_id").sort_index()
        ref = csv.groupby("plant_id").agg(n=("reading_id", "count"),
                                          prod=("production_kg", "sum"),
                                          emis=("emission_kg", "sum")).sort_index()
        check("readings per plant", (db.n == ref.n).all())
        check("total production per plant (rel. tol 1e-9)",
              ((db["prod"] - ref["prod"]).abs() <= 1e-9 * ref["prod"]).all())
        check("total emissions per plant (rel. tol 1e-9)",
              ((db.emis - ref.emis).abs() <= 1e-9 * ref.emis).all())

        # intensity must be computed from aggregated totals, not averaged
        ref_int = (ref.emis / ref["prod"]).round(4)
        db_int = (db.emis / db["prod"]).round(4)
        check("plant intensity = total emissions / total production", (ref_int == db_int).all())

        # --- zero-production handling --------------------------------------------------
        zero_csv = int((csv.production_kg == 0).sum())
        zero_db = one("MATCH (r:ProductionReading) WHERE r.production_kg = 0 RETURN count(r)")
        null_db = one("MATCH (r:ProductionReading) WHERE r.emission_intensity IS NULL RETURN count(r)")
        check("zero-production intervals", zero_db == zero_csv, f"{zero_db} vs {zero_csv}")
        check("null intensity only where production is zero", null_db == zero_csv, f"{null_db} null")

        # --- indexes / constraints present ----------------------------------------------
        idx = {r["name"]: r["state"] for r in s.run("SHOW INDEXES YIELD name, state").data()}
        want = ["plant_id_unique", "unit_id_unique", "product_id_unique",
                "reading_id_unique", "reading_plant_time", "reading_time"]
        check("constraints/indexes online", all(idx.get(n) == "ONLINE" for n in want),
              ", ".join(f"{n}:{idx.get(n, 'missing')}" for n in want if idx.get(n) != "ONLINE") or "all online")

    print(f"\n{'ALL CHECKS PASSED' if not failures else 'FAILED: ' + ', '.join(failures)}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
