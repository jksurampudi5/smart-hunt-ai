import json
from pathlib import Path
from typing import Any

from ..database import get_db

QUESTION_BANK = {
    "sql": [
        {
            "q": "Write a SQL query to deduplicate records keeping only the latest event per user_id.",
            "a": "Use ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY updated_at DESC) and filter rn = 1.",
            "code": "SELECT * FROM (SELECT *, ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY updated_at DESC) rn FROM events) t WHERE rn = 1;",
        }
    ],
    "pyspark": [
        {
            "q": "How do you handle data skew in a PySpark join?",
            "a": "Use broadcast() for small dimension tables, or salting keys for large-to-large joins, and enable AQE (spark.sql.adaptive.enabled=true).",
            "code": "from pyspark.sql.functions import broadcast\ndf_joined = fact_df.join(broadcast(dim_df), 'key')",
        }
    ],
    "aws": [
        {
            "q": "How do you optimize Amazon Athena query costs and latency over S3?",
            "a": "Store data in columnar Parquet/ORC, partition by date/region, use partition projection, and compress with Snappy/Zstd.",
            "code": "TBLPROPERTIES ('projection.enabled'='true', 'projection.dt.type'='date', 'projection.dt.format'='yyyy-MM-dd')",
        }
    ],
    "snowflake": [
        {
            "q": "When should you define a Clustering Key in Snowflake?",
            "a": "On multi-terabyte tables where queries frequently filter or join on specific high-cardinality columns not aligned with natural ingestion order.",
            "code": "ALTER TABLE fact_sales CLUSTER BY (sale_date, region_id);",
        }
    ],
    "databricks": [
        {
            "q": "Explain Delta Lake Z-Ordering and VACUUM.",
            "a": "OPTIMIZE ZORDER BY co-locates related information in the same files for data skipping; VACUUM removes unreferenced old files past retention.",
            "code": "OPTIMIZE gold.fact_orders ZORDER BY (customer_id);\nVACUUM gold.fact_orders RETAIN 168 HOURS;",
        }
    ],
    "system_design": [
        {
            "q": "Design a Medallion Lakehouse (Bronze/Silver/Gold) for 10M+ daily transactional records.",
            "a": "Bronze: raw immutable Parquet/Delta landing on S3; Silver: schema-enforced, deduplicated MERGE upserts; Gold: Kimball star-schema marts.",
            "code": "# Bronze -> Silver MERGE\nDeltaTable.forName(spark, 'silver.txns').alias('t').merge(src.alias('s'), 't.id = s.id').whenMatchedUpdateAll().whenNotMatchedInsertAll().execute()",
        }
    ],
}


def generate_interview_prep(job_id: int, db_path: Path | None = None) -> dict[str, Any]:
    with get_db(db_path) as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            raise ValueError(f"Job {job_id} not found")
        job = dict(row)
        req_skills = [s.lower() for s in json.loads(job["required_skills"] or "[]")]

    sections: dict[str, list[dict[str, str]]] = {
        "sql": QUESTION_BANK["sql"],
        "pyspark": QUESTION_BANK["pyspark"],
        "system_design": QUESTION_BANK["system_design"],
    }
    if any("aws" in s or "glue" in s or "athena" in s for s in req_skills):
        sections["aws"] = QUESTION_BANK["aws"]
    if "snowflake" in req_skills:
        sections["snowflake"] = QUESTION_BANK["snowflake"]
    if "databricks" in req_skills or "delta lake" in req_skills:
        sections["databricks"] = QUESTION_BANK["databricks"]

    prep = {
        "job_id": job_id,
        "company": job["company"],
        "title": job["title"],
        "sections": sections,
    }
    with get_db(db_path) as conn:
        conn.execute(
            "INSERT INTO interview_prep (job_id, prep_json) VALUES (?, ?)",
            (job_id, json.dumps(prep)),
        )
        conn.commit()
    return prep
