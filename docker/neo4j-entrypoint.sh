#!/bin/bash
# Neo4j entrypoint wrapper:
#   1. Start Neo4j in the background
#   2. Wait for it to be ready
#   3. If the KG hasn't been loaded yet (no _LoadMarker node), run load.cypher
#   4. Hand control back to Neo4j so the container stays alive
#
# Idempotent: second boot sees the marker and skips the load.

set -e

NEO4J_USER="${NEO4J_USER:-neo4j}"

# Derive password from NEO4J_AUTH if set (format: neo4j/<password>)
if [ -n "${NEO4J_AUTH:-}" ] && [ "$NEO4J_AUTH" != "none" ]; then
  NEO4J_PASSWORD="${NEO4J_AUTH#*/}"
else
  NEO4J_PASSWORD="${NEO4J_PASSWORD:-Welcome1}"
fi

echo "[entrypoint] Starting Neo4j in background..."
/startup/docker-entrypoint.sh neo4j &
NEO4J_PID=$!

echo "[entrypoint] Waiting for Neo4j to accept Bolt connections..."
for i in $(seq 1 90); do
  if cypher-shell -a "bolt://localhost:7687" -u "$NEO4J_USER" -p "$NEO4J_PASSWORD" \
      "RETURN 1" >/dev/null 2>&1; then
    echo "[entrypoint] Neo4j is ready."
    break
  fi
  sleep 2
done

# Fail fast if we never connected
if ! cypher-shell -a "bolt://localhost:7687" -u "$NEO4J_USER" -p "$NEO4J_PASSWORD" \
     "RETURN 1" >/dev/null 2>&1; then
  echo "[entrypoint] ERROR: Neo4j did not become ready within 3 minutes." >&2
  kill $NEO4J_PID 2>/dev/null || true
  exit 1
fi

# Check for load marker
LOADED=$(cypher-shell -a "bolt://localhost:7687" -u "$NEO4J_USER" -p "$NEO4J_PASSWORD" \
  --format plain \
  "MATCH (m:_LoadMarker {id: 'icd10'}) RETURN count(m) AS c" 2>/dev/null \
  | tail -1 | tr -d '[:space:]' || echo "0")

if [ "$LOADED" = "1" ]; then
  echo "[entrypoint] ICD-10 KG already loaded — skipping bootstrap."
else
  echo "[entrypoint] Loading ICD-10 KG from /var/lib/neo4j/import/ (this takes 1-2 min)..."
  cypher-shell -a "bolt://localhost:7687" -u "$NEO4J_USER" -p "$NEO4J_PASSWORD" \
    --file /bootstrap/load.cypher
  echo "[entrypoint] ICD-10 KG loaded."
fi

# Hand back to Neo4j — container stays alive as long as neo4j runs
wait $NEO4J_PID
