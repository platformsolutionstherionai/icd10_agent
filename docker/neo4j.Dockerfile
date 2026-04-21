# Self-bootstrapping Neo4j image for the ICD-10 KG.
# Bundles all 73,894 ICD-10 codes (CSV) and loads them on first boot.
# Works locally (docker compose) and on Render (private service).

FROM neo4j:5.20-community

# Bundled CSVs and load script — baked into the image, not volume-mounted,
# so the image works standalone on any host (Render, Fly, Railway, etc).
COPY neo4j_init/*.csv       /var/lib/neo4j/import/
COPY neo4j_init/load.cypher /bootstrap/load.cypher
COPY docker/neo4j-entrypoint.sh /bootstrap/entrypoint.sh
RUN chmod +x /bootstrap/entrypoint.sh

# LOAD CSV security + heap tuning
ENV NEO4J_dbms_security_allow__csv__import__from__file__urls=true \
    NEO4J_server_memory_heap_initial__size=512m \
    NEO4J_server_memory_heap_max__size=2G \
    NEO4J_server_memory_pagecache_size=1G \
    NEO4J_server_default__listen__address=0.0.0.0

EXPOSE 7474 7687

ENTRYPOINT ["/bootstrap/entrypoint.sh"]
