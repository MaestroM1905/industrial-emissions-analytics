# Industrial Production & Emissions Analytics

An end-to-end analytics project on **synthetic** industrial data: five simulated plants, 2-hour readings of production and CO₂e emissions, stored as a graph in Neo4j and explored in a Streamlit dashboard.

**Live demo:** https://industrial-emissions-analytics.streamlit.app/

<!-- Add screenshots: docs/overview.png, docs/intensity.png, docs/graph.png -->
![Dashboard overview](docs/overview.png)

## What it answers

- Which plants emit the most, and how is each plant's **emission intensity** (kg CO₂e per kg of product) changing?
- Is a change real, or just the plant switching between products?
- Which intervals look abnormal, and how reliable is the detector?

## Two findings from the data

**1. Product mix can fake a trend.** Raw monthly intensity made the textile plant look up to ~20% worse and the fertilizer plant ~10% better. Both were just product switching. Holding the product mix constant, those changes drop to under 1%, while the aluminium smelter's genuine efficiency loss (about +6%) stands out.

**2. Detector accuracy depends on how subtle the problem is.** A simple Z-score detector (per plant and product) finds every large injected spike, but against +10% spikes at threshold 3.0 it finds about 87% with about 79% of its flags correct. Lowering the threshold to 2.5 finds more (93%) but only 46% of flags are real. The dashboard includes this stress test.

## Architecture

```
Python generator  ->  CSV  ->  Python loader  ->  Neo4j AuraDB (graph)
                                                       |
                                  analytics/ (pandas)  ->  Streamlit dashboard
```

- **Graph model:** `(:Plant)-[:HAS_UNIT]->(:ProductionUnit)`, `(:Plant)-[:PRODUCES]->(:Product)`, `(:Plant)-[:HAS_READING]->(:ProductionReading)-[:OF_PRODUCT]->(:Product)`
- **Ingestion:** batched, idempotent `MERGE` loads with an ingestion log (Python loader).
- **Analytics:** daily / weekly / monthly aggregation, rolling intensity, mix-adjusted intensity, correlations, Z-score anomalies, detector stress test. Intensity is always total emissions ÷ total production, never an average of ratios.
- **Dashboard:** six pages (an animated Home page, Overview, Emission intensity, Comparative analysis, Anomalies, Graph explorer). Falls back to the bundled CSV if the database is unreachable.
- **Tests:** 17 unit tests with hand-calculated expected values, plus a database verification script that cross-checks totals against the CSV.

## Run it locally

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows  (Mac/Linux: source .venv/bin/activate)
pip install -r requirements.txt

python generator/generate_data.py        # optional: data is already in data/
python generator/validate_data.py

cp .env.example .env                     # then fill in your Neo4j AuraDB credentials
cd database
python load_to_aura.py
python verify_load.py
cd ..

python -m pytest -q
streamlit run dashboard/app.py
```

Without credentials the dashboard runs from the CSV in `data/`.

## Project structure

```
analytics/    calculations (pure pandas), database queries, summary script
dashboard/    Streamlit app (app.py, common.py, views/)
database/     schema.cypher, loader, verification
generator/    synthetic data generator and validator
data/         generated CSVs and reference tables
tests/        unit tests
```

## Design decisions

| Considered | Decision and reason |
|---|---|
| Grafana | Streamlit allows a custom Python analytics app |
| Seeq | Commercial licence; this is a free project |
| Cloud-hosted Node-RED | Avoids hosting cost and public exposure |
| Live plant data | Synthetic data keeps the project independent of company data |
| Machine-failure prediction | Outside the production-and-emissions scope |
| Energy analytics | Possible future extension |
| Time-weighted averages | Fixed 2-hour sampling makes ordinary averages sufficient |
| Mandatory machine learning | Establish statistical baselines first |
| Pre-aggregated data | Raw readings allow flexible daily/weekly/monthly views |

## Limitations

- All data is synthetic and illustrative. Emission factors are not calibrated to real facilities.
- Plants in different industries are not comparable on absolute intensity, so comparisons are made against each plant's own baseline.
- Detection is evaluated on injected spikes only; real plant data would be messier.
