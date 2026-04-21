#!/bin/bash
# Neo4j bootstrap: loads the ICD-10 KG via cypher-shell if the DB is empty.
# Idempotent — safe to re-run; checks for _LoadMarker before doing anything.
set -euo pipefail

NEO4J_HOST="${NEO4J_HOST:-neo4j}"
NEO4J_USER="${NEO4J_USER:-neo4j}"
NEO4J_PASSWORD="${NEO4J_PASSWORD:-Welcome1}"

echo "[bootstrap] Waiting for Neo4j at ${NEO4J_HOST}:7687 ..."
for i in $(seq 1 60); do
  if cypher-shell -a "bolt://${NEO4J_HOST}:7687" -u "$NEO4J_USER" -p "$NEO4J_PASSWORD" \
      "RETURN 1 AS ok" >/dev/null 2>&1; then
    echo "[bootstrap] Neo4j is ready."
    break
  fi
  sleep 2
done

echo "[bootstrap] Checking for existing load marker..."
LOADED=$(cypher-shell -a "bolt://${NEO4J_HOST}:7687" -u "$NEO4J_USER" -p "$NEO4J_PASSWORD" \
  --format plain \
  "MATCH (m:_LoadMarker {id: 'icd10'}) RETURN count(m) AS c" | tail -1 | tr -d '[:space:]')

if [ "$LOADED" = "1" ]; then
  echo "[bootstrap] ICD-10 KG already loaded — skipping."
  exit 0
fi

echo "[bootstrap] Loading ICD-10 KG from CSVs (this takes 1-2 min) ..."
cypher-shell -a "bolt://${NEO4J_HOST}:7687" -u "$NEO4J_USER" -p "$NEO4J_PASSWORD" \
  --file /bootstrap/load.cypher

echo "[bootstrap] ICD-10 KG loaded successfully."
