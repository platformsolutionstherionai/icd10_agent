"""Initialize the Neo4j schema: constraints, indexes, and sample data.

Usage:
    python -m db.init_schema [--uri URI] [--user USER] [--password PWD] [--sample-data]
"""

from __future__ import annotations

import argparse
import logging
import sys

from db.client import Neo4jClient

logger = logging.getLogger(__name__)

CONSTRAINTS = [
    "CREATE CONSTRAINT icd10_chapter_id IF NOT EXISTS FOR (ch:ICD10Chapter) REQUIRE ch.chapter_id IS UNIQUE",
    "CREATE CONSTRAINT icd10_category_code IF NOT EXISTS FOR (cat:ICD10Category) REQUIRE cat.category_code IS UNIQUE",
    "CREATE CONSTRAINT icd10_subcat_code IF NOT EXISTS FOR (s:ICD10Subcategory) REQUIRE s.subcategory_code IS UNIQUE",
    "CREATE CONSTRAINT icd10_code_code IF NOT EXISTS FOR (c:ICD10Code) REQUIRE c.code IS UNIQUE",
]

INDEXES = [
    "CREATE INDEX icd10_code_short_desc IF NOT EXISTS FOR (c:ICD10Code) ON (c.short_description)",
    "CREATE INDEX icd10_code_long_desc IF NOT EXISTS FOR (c:ICD10Code) ON (c.long_description)",
]

SAMPLE_DATA = """
// Chapters
MERGE (ch_I:ICD10Chapter {letter: 'I', name: 'Diseases of the circulatory system'})
MERGE (ch_E:ICD10Chapter {letter: 'E', name: 'Endocrine, nutritional and metabolic diseases'})
MERGE (ch_J:ICD10Chapter {letter: 'J', name: 'Diseases of the respiratory system'})
MERGE (ch_M:ICD10Chapter {letter: 'M', name: 'Diseases of the musculoskeletal system and connective tissue'})
MERGE (ch_G:ICD10Chapter {letter: 'G', name: 'Diseases of the nervous system'})

// Categories
MERGE (cat_I10:ICD10Category {code: 'I10', prefix_letter: 'I'})
MERGE (cat_I25:ICD10Category {code: 'I25', prefix_letter: 'I'})
MERGE (cat_E11:ICD10Category {code: 'E11', prefix_letter: 'E'})
MERGE (cat_J18:ICD10Category {code: 'J18', prefix_letter: 'J'})
MERGE (cat_J45:ICD10Category {code: 'J45', prefix_letter: 'J'})
MERGE (cat_M54:ICD10Category {code: 'M54', prefix_letter: 'M'})
MERGE (cat_G43:ICD10Category {code: 'G43', prefix_letter: 'G'})

// Chapter → Category
MERGE (ch_I)-[:HAS_CATEGORY]->(cat_I10)
MERGE (ch_I)-[:HAS_CATEGORY]->(cat_I25)
MERGE (ch_E)-[:HAS_CATEGORY]->(cat_E11)
MERGE (ch_J)-[:HAS_CATEGORY]->(cat_J18)
MERGE (ch_J)-[:HAS_CATEGORY]->(cat_J45)
MERGE (ch_M)-[:HAS_CATEGORY]->(cat_M54)
MERGE (ch_G)-[:HAS_CATEGORY]->(cat_G43)

// Codes
MERGE (c_I10:ICD10Code {code: 'I10', short_description: 'Essential hypertension', long_description: 'Essential (primary) hypertension'})
MERGE (c_I259:ICD10Code {code: 'I259', short_description: 'Chronic ischemic heart disease', long_description: 'Chronic ischemic heart disease, unspecified'})
MERGE (c_E119:ICD10Code {code: 'E119', short_description: 'Type 2 diabetes mellitus', long_description: 'Type 2 diabetes mellitus without complications'})
MERGE (c_E1165:ICD10Code {code: 'E1165', short_description: 'Type 2 diabetes with hyperglycemia', long_description: 'Type 2 diabetes mellitus with hyperglycemia'})
MERGE (c_J189:ICD10Code {code: 'J189', short_description: 'Pneumonia, unspecified', long_description: 'Pneumonia, unspecified organism'})
MERGE (c_J181:ICD10Code {code: 'J181', short_description: 'Lobar pneumonia', long_description: 'Lobar pneumonia, unspecified organism'})
MERGE (c_J4520:ICD10Code {code: 'J4520', short_description: 'Mild intermittent asthma', long_description: 'Mild intermittent asthma, uncomplicated'})
MERGE (c_J4530:ICD10Code {code: 'J4530', short_description: 'Mild persistent asthma', long_description: 'Mild persistent asthma, uncomplicated'})
MERGE (c_J4540:ICD10Code {code: 'J4540', short_description: 'Moderate persistent asthma', long_description: 'Moderate persistent asthma, uncomplicated'})
MERGE (c_J4550:ICD10Code {code: 'J4550', short_description: 'Severe persistent asthma', long_description: 'Severe persistent asthma, uncomplicated'})
MERGE (c_M5416:ICD10Code {code: 'M5416', short_description: 'Radiculopathy, lumbar', long_description: 'Radiculopathy, lumbar region'})
MERGE (c_M5417:ICD10Code {code: 'M5417', short_description: 'Radiculopathy, lumbosacral', long_description: 'Radiculopathy, lumbosacral region'})
MERGE (c_M545:ICD10Code {code: 'M545', short_description: 'Low back pain', long_description: 'Low back pain'})
MERGE (c_G4300:ICD10Code {code: 'G4300', short_description: 'Migraine without aura', long_description: 'Migraine without aura, not intractable'})
MERGE (c_G4310:ICD10Code {code: 'G4310', short_description: 'Migraine with aura', long_description: 'Migraine with aura, not intractable'})
MERGE (c_G43909:ICD10Code {code: 'G43909', short_description: 'Migraine, unspecified', long_description: 'Migraine, unspecified, not intractable, without status migrainosus'})

// Category → Code
MERGE (cat_I10)-[:HAS_CODE]->(c_I10)
MERGE (cat_I25)-[:HAS_CODE]->(c_I259)
MERGE (cat_E11)-[:HAS_CODE]->(c_E119)
MERGE (cat_E11)-[:HAS_CODE]->(c_E1165)
MERGE (cat_J18)-[:HAS_CODE]->(c_J189)
MERGE (cat_J18)-[:HAS_CODE]->(c_J181)
MERGE (cat_J45)-[:HAS_CODE]->(c_J4520)
MERGE (cat_J45)-[:HAS_CODE]->(c_J4530)
MERGE (cat_J45)-[:HAS_CODE]->(c_J4540)
MERGE (cat_J45)-[:HAS_CODE]->(c_J4550)
MERGE (cat_M54)-[:HAS_CODE]->(c_M5416)
MERGE (cat_M54)-[:HAS_CODE]->(c_M5417)
MERGE (cat_M54)-[:HAS_CODE]->(c_M545)
MERGE (cat_G43)-[:HAS_CODE]->(c_G4300)
MERGE (cat_G43)-[:HAS_CODE]->(c_G4310)
MERGE (cat_G43)-[:HAS_CODE]->(c_G43909)
"""


def init_schema(client: Neo4jClient, load_sample: bool = False) -> None:
    """Create constraints, indexes, and optionally load sample data."""
    logger.info("Creating constraints...")
    for stmt in CONSTRAINTS:
        client.run(stmt)
        logger.info("  ✓ %s", stmt.split("FOR")[0].strip())

    logger.info("Creating indexes...")
    for stmt in INDEXES:
        client.run(stmt)
        logger.info("  ✓ %s", stmt.split("FOR")[0].strip())

    if load_sample:
        logger.info("Loading sample ICD-10 data...")
        client.run(SAMPLE_DATA)
        logger.info("  ✓ Sample data loaded")

    logger.info("Schema initialization complete.")


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")

    parser = argparse.ArgumentParser(description="Initialize Neo4j ICD-10 schema")
    parser.add_argument("--uri", default="neo4j://127.0.0.1:7687")
    parser.add_argument("--user", default="neo4j")
    parser.add_argument("--password", default="Welcome1")
    parser.add_argument("--database", default="neo4j")
    parser.add_argument("--sample-data", action="store_true", help="Load sample ICD-10 codes")
    args = parser.parse_args()

    client = Neo4jClient.get_instance()
    client.connect(args.uri, args.user, args.password, args.database)

    try:
        init_schema(client, load_sample=args.sample_data)
    finally:
        client.close()


if __name__ == "__main__":
    main()
