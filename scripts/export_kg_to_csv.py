"""Export the Neo4j ICD-10 knowledge graph to CSV files for bundling.

Dumps nodes and relationships into ./neo4j_init/ so the Docker Compose
stack can bootstrap a fresh Neo4j container with all 73k+ codes.

Usage:
    python -m scripts.export_kg_to_csv
"""

from __future__ import annotations

import csv
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from db.client import Neo4jClient  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
log = logging.getLogger("export_kg")

OUT_DIR = Path(__file__).resolve().parent.parent / "neo4j_init"
OUT_DIR.mkdir(exist_ok=True)

# CSV batch size for streaming fetches
BATCH = 10000


def _write_csv(path: Path, header: list[str], rows) -> int:
    count = 0
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        for row in rows:
            w.writerow(row)
            count += 1
    return count


def export_chapters(client: Neo4jClient) -> None:
    log.info("Exporting ICD10Chapter nodes...")
    recs = client.run(
        "MATCH (n:ICD10Chapter) RETURN n.chapter_id AS chapter_id, "
        "n.title AS title, n.range_start AS range_start, n.range_end AS range_end, "
        "n.sequence AS sequence"
    )
    n = _write_csv(
        OUT_DIR / "chapters.csv",
        ["chapter_id", "title", "range_start", "range_end", "sequence"],
        ((r["chapter_id"], r["title"], r["range_start"], r["range_end"], r["sequence"]) for r in recs),
    )
    log.info("  wrote %d chapters", n)


def export_categories(client: Neo4jClient) -> None:
    log.info("Exporting ICD10Category nodes...")
    recs = client.run(
        "MATCH (n:ICD10Category) RETURN n.category_code AS category_code, "
        "n.dotted_code AS dotted_code"
    )
    n = _write_csv(
        OUT_DIR / "categories.csv",
        ["category_code", "dotted_code"],
        ((r["category_code"], r["dotted_code"]) for r in recs),
    )
    log.info("  wrote %d categories", n)


def export_subcategories(client: Neo4jClient) -> None:
    log.info("Exporting ICD10Subcategory nodes...")
    recs = client.run(
        "MATCH (n:ICD10Subcategory) RETURN n.subcategory_code AS subcategory_code, "
        "n.dotted_code AS dotted_code, n.level AS level"
    )
    n = _write_csv(
        OUT_DIR / "subcategories.csv",
        ["subcategory_code", "dotted_code", "level"],
        ((r["subcategory_code"], r["dotted_code"], r["level"]) for r in recs),
    )
    log.info("  wrote %d subcategories", n)


def export_codes(client: Neo4jClient) -> None:
    log.info("Exporting ICD10Code nodes (streaming)...")
    out = OUT_DIR / "codes.csv"
    total = 0
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "code", "short_description", "long_description",
            "dotted_code", "code_length", "status", "fiscal_year",
        ])
        skip = 0
        while True:
            recs = client.run(
                "MATCH (n:ICD10Code) RETURN n.code AS code, "
                "n.short_description AS short_description, "
                "n.long_description AS long_description, "
                "n.dotted_code AS dotted_code, n.code_length AS code_length, "
                "n.status AS status, n.fiscal_year AS fiscal_year "
                "ORDER BY n.code SKIP $skip LIMIT $limit",
                skip=skip, limit=BATCH,
            )
            if not recs:
                break
            for r in recs:
                w.writerow([
                    r["code"], r["short_description"], r["long_description"],
                    r["dotted_code"], r["code_length"], r["status"], r["fiscal_year"],
                ])
            total += len(recs)
            skip += BATCH
            log.info("  ... %d codes", total)
    log.info("  wrote %d codes", total)


def export_rel(client: Neo4jClient, from_label: str, rel: str, to_label: str,
               from_key: str, to_key: str, filename: str) -> None:
    log.info("Exporting relationship %s → %s → %s ...", from_label, rel, to_label)
    out = OUT_DIR / filename
    total = 0
    with out.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["start_id", "end_id"])
        skip = 0
        while True:
            recs = client.run(
                f"MATCH (a:{from_label})-[:{rel}]->(b:{to_label}) "
                f"RETURN a.{from_key} AS start_id, b.{to_key} AS end_id "
                f"ORDER BY a.{from_key}, b.{to_key} SKIP $skip LIMIT $limit",
                skip=skip, limit=BATCH,
            )
            if not recs:
                break
            for r in recs:
                w.writerow([r["start_id"], r["end_id"]])
            total += len(recs)
            skip += BATCH
    log.info("  wrote %d rows to %s", total, filename)


def main() -> None:
    client = Neo4jClient.get_instance()
    client.connect("neo4j://127.0.0.1:7687", "neo4j", "Welcome1")
    try:
        export_chapters(client)
        export_categories(client)
        export_subcategories(client)
        export_codes(client)
        export_rel(client, "ICD10Chapter", "HAS_CATEGORY", "ICD10Category",
                   "chapter_id", "category_code", "rel_chapter_category.csv")
        export_rel(client, "ICD10Category", "HAS_SUBCATEGORY", "ICD10Subcategory",
                   "category_code", "subcategory_code", "rel_category_subcategory.csv")
        export_rel(client, "ICD10Subcategory", "HAS_CODE", "ICD10Code",
                   "subcategory_code", "code", "rel_subcategory_code.csv")
        log.info("All CSVs written to %s", OUT_DIR)
    finally:
        client.close()


if __name__ == "__main__":
    main()
