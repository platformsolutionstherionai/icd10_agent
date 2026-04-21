// ICD-10 Knowledge Graph bootstrap
// Runs once on first container start; CSVs mounted at /var/lib/neo4j/import/

// ── Constraints & Indexes ──
CREATE CONSTRAINT icd10_chapter_id    IF NOT EXISTS FOR (n:ICD10Chapter)     REQUIRE n.chapter_id       IS UNIQUE;
CREATE CONSTRAINT icd10_category_code IF NOT EXISTS FOR (n:ICD10Category)    REQUIRE n.category_code    IS UNIQUE;
CREATE CONSTRAINT icd10_subcat_code   IF NOT EXISTS FOR (n:ICD10Subcategory) REQUIRE n.subcategory_code IS UNIQUE;
CREATE CONSTRAINT icd10_code_code     IF NOT EXISTS FOR (n:ICD10Code)        REQUIRE n.code             IS UNIQUE;
CREATE INDEX icd10_code_long_desc     IF NOT EXISTS FOR (n:ICD10Code)        ON (n.long_description);
CREATE INDEX icd10_code_short_desc    IF NOT EXISTS FOR (n:ICD10Code)        ON (n.short_description);

// ── Load ICD10Chapter nodes ──
LOAD CSV WITH HEADERS FROM 'file:///chapters.csv' AS row
MERGE (n:ICD10Chapter {chapter_id: row.chapter_id})
SET n.title       = row.title,
    n.range_start = row.range_start,
    n.range_end   = row.range_end,
    n.sequence    = toInteger(row.sequence);

// ── Load ICD10Category nodes ──
LOAD CSV WITH HEADERS FROM 'file:///categories.csv' AS row
MERGE (n:ICD10Category {category_code: row.category_code})
SET n.dotted_code = row.dotted_code;

// ── Load ICD10Subcategory nodes ──
LOAD CSV WITH HEADERS FROM 'file:///subcategories.csv' AS row
CALL {
  WITH row
  MERGE (n:ICD10Subcategory {subcategory_code: row.subcategory_code})
  SET n.dotted_code = row.dotted_code,
      n.level       = toInteger(row.level)
} IN TRANSACTIONS OF 5000 ROWS;

// ── Load ICD10Code nodes ──
LOAD CSV WITH HEADERS FROM 'file:///codes.csv' AS row
CALL {
  WITH row
  MERGE (n:ICD10Code {code: row.code})
  SET n.short_description = row.short_description,
      n.long_description  = row.long_description,
      n.dotted_code       = row.dotted_code,
      n.code_length       = toInteger(row.code_length),
      n.status            = row.status,
      n.fiscal_year       = toInteger(row.fiscal_year)
} IN TRANSACTIONS OF 5000 ROWS;

// ── Relationships: Chapter -> Category ──
LOAD CSV WITH HEADERS FROM 'file:///rel_chapter_category.csv' AS row
CALL {
  WITH row
  MATCH (a:ICD10Chapter  {chapter_id:    row.start_id})
  MATCH (b:ICD10Category {category_code: row.end_id})
  MERGE (a)-[:HAS_CATEGORY]->(b)
} IN TRANSACTIONS OF 5000 ROWS;

// ── Relationships: Category -> Subcategory ──
LOAD CSV WITH HEADERS FROM 'file:///rel_category_subcategory.csv' AS row
CALL {
  WITH row
  MATCH (a:ICD10Category    {category_code:    row.start_id})
  MATCH (b:ICD10Subcategory {subcategory_code: row.end_id})
  MERGE (a)-[:HAS_SUBCATEGORY]->(b)
} IN TRANSACTIONS OF 5000 ROWS;

// ── Relationships: Subcategory -> Code ──
LOAD CSV WITH HEADERS FROM 'file:///rel_subcategory_code.csv' AS row
CALL {
  WITH row
  MATCH (a:ICD10Subcategory {subcategory_code: row.start_id})
  MATCH (b:ICD10Code        {code:             row.end_id})
  MERGE (a)-[:HAS_CODE]->(b)
} IN TRANSACTIONS OF 5000 ROWS;

// ── Final marker: record that load completed ──
MERGE (m:_LoadMarker {id: 'icd10'})
SET m.completed_at = datetime(),
    m.code_count   = 73894;
