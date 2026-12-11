// =============================================================================
// Graph schema - Industrial Production & Emissions Analytics Platform
// Target: Neo4j 5.x (AuraDB Free). Safe to run repeatedly (IF NOT EXISTS).
// Statements are separated by semicolons; load_to_aura.py applies them in order.
//
// Graph model
//   (:Plant)-[:HAS_UNIT]->(:ProductionUnit)
//   (:Plant)-[:PRODUCES]->(:Product)
//   (:Plant)-[:HAS_READING]->(:ProductionReading)
//   (:ProductionReading)-[:OF_PRODUCT]->(:Product)     <- extension to spec 4.2
//
// OF_PRODUCT records which product the plant was making in that interval, so
// product-level analysis does not need a string match on a property.
// =============================================================================

// ---- Uniqueness constraints (also create the backing indexes) ---------------
CREATE CONSTRAINT plant_id_unique IF NOT EXISTS
FOR (p:Plant) REQUIRE p.plant_id IS UNIQUE;

CREATE CONSTRAINT unit_id_unique IF NOT EXISTS
FOR (u:ProductionUnit) REQUIRE u.unit_id IS UNIQUE;

CREATE CONSTRAINT product_id_unique IF NOT EXISTS
FOR (p:Product) REQUIRE p.product_id IS UNIQUE;

// reading_id = <plant_id>-<YYYYMMDDTHHMM>; makes MERGE idempotent on retry
CREATE CONSTRAINT reading_id_unique IF NOT EXISTS
FOR (r:ProductionReading) REQUIRE r.reading_id IS UNIQUE;

// ---- Indexes for the common dashboard lookups --------------------------------
// plant + time range (most queries)
CREATE INDEX reading_plant_time IF NOT EXISTS
FOR (r:ProductionReading) ON (r.plant_id, r.timestamp);

// time range across all plants (comparative views)
CREATE INDEX reading_time IF NOT EXISTS
FOR (r:ProductionReading) ON (r.timestamp);
