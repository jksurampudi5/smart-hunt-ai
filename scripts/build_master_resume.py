import asyncio
import json
from pathlib import Path
from docx import Document
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent.parent
MASTER_JSON = ROOT / "data" / "resume_master.json"
OUT_DIR = ROOT / "data" / "master_resume"
PDF_PATH = OUT_DIR / "jayakrishna_surampudi_data_engineer_3yoe.pdf"
DOCX_PATH = OUT_DIR / "jayakrishna_surampudi_data_engineer_3yoe.docx"


def build_html(data: dict) -> str:
    links = data.get("links", {})
    exp_html = ""
    for e in data["experience"]:
        client_str = f" | Client: {e['client']}" if e.get("client") else ""
        bullets_html = "".join(f"<li>{b}</li>" for b in e["bullets"])
        exp_html += f"""
        <div class="job">
            <div class="job-header">
                <span class="role">{e['role']}</span>
                <span class="dates">{e['dates']}</span>
            </div>
            <div class="company">{e['company']}{client_str} &mdash; {e['location']}</div>
            <ul>{bullets_html}</ul>
        </div>
        """

    certs_html = "".join(f"<li>{c}</li>" for c in data.get("certificates", []))
    edu = data["education"]

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<style>
  @page {{ size: A4; margin: 14mm 15mm; }}
  body {{
    font-family: Arial, Helvetica, sans-serif;
    font-size: 10pt;
    line-height: 1.42;
    color: #1a1a1a;
    background: #ffffff;
    margin: 0;
  }}
  h1 {{ font-size: 18pt; margin: 0 0 2px 0; color: #0f172a; letter-spacing: 0.5px; }}
  .headline {{ font-size: 10.5pt; font-weight: bold; color: #334155; margin-bottom: 4px; }}
  .contact {{ font-size: 9.2pt; color: #334155; margin-bottom: 12px; border-bottom: 1.5px solid #0f172a; padding-bottom: 8px; }}
  h2 {{
    font-size: 11pt;
    text-transform: uppercase;
    color: #0f172a;
    border-bottom: 1px solid #cbd5e1;
    padding-bottom: 2px;
    margin: 12px 0 6px 0;
    page-break-after: avoid;
  }}
  p {{ margin: 0 0 6px 0; }}
  .job {{ margin-bottom: 10px; page-break-inside: avoid; }}
  .job-header {{ display: flex; justify-content: space-between; font-weight: bold; font-size: 10pt; }}
  .company {{ font-style: italic; color: #334155; font-size: 9.5pt; margin-bottom: 3px; }}
  ul {{ margin: 2px 0 0 0; padding-left: 16px; }}
  li {{ margin-bottom: 2.5px; }}
  .skills-group {{ margin-bottom: 4px; }}
</style>
</head>
<body>
  <h1>{data['name']}</h1>
  <div class="headline">Data Engineer | 3+ Years Experience | PySpark, SQL, AWS (Glue, S3, Lambda, Athena, EMR), Databricks, Delta Lake, Snowflake, dbt &amp; Airflow</div>
  <div class="contact">
    {data['email']} | {data['phone']} | {data['location']} |
    LinkedIn: {links.get('linkedin', '')} | GitHub: {links.get('github', '')} | Portfolio: {links.get('portfolio', '')}
  </div>

  <h2>Professional Summary</h2>
  <p>
    Results-driven Data Engineer with 3+ years of hands-on experience architecting, operating, and scaling distributed big data pipelines and dimensional data models processing billions of rows across AWS and Cloud Lakehouse platforms. Specialized in Kimball Star/Snowflake dimensional modeling, SCD Type 1 &amp; 2, and Medallion Lakehouses (Bronze/Silver/Gold) on Amazon S3 and Databricks. Proven track record of slashing nightly batch runtimes by 60%+, cutting cloud compute costs by 60%+, and establishing automated PyTest and dbt data quality frameworks.
  </p>

  <h2>Technical Skills</h2>
  <div class="skills-group"><strong>Programming &amp; Query Languages:</strong> Python (PySpark, Boto3, Pandas, NumPy, PyTest), Advanced SQL (ANSI SQL, Window Functions, CTEs, Query Tuning), SparkSQL, HiveQL, PL/SQL, Bash</div>
  <div class="skills-group"><strong>Big Data &amp; Lakehouse:</strong> Apache Spark, PySpark (Catalyst Optimizer, Broadcast Joins, Partition Pruning), Databricks, Delta Lake (ACID, Z-Ordering, Time Travel, MERGE, VACUUM/OPTIMIZE), Apache Kafka, Spark Structured Streaming, Hadoop, Hive, HDFS, Sqoop</div>
  <div class="skills-group"><strong>AWS Cloud &amp; Warehousing:</strong> Amazon S3, AWS Glue, Amazon Athena, AWS Lambda, Amazon EMR, Amazon Kinesis, Amazon CloudWatch, AWS IAM, Amazon Aurora / PostgreSQL, Snowflake</div>
  <div class="skills-group"><strong>Orchestration, Modeling &amp; DevOps:</strong> Apache Airflow (Dynamic DAGs, TaskFlow API), dbt (Incremental Models, Schema Tests), Dimensional Modeling (Kimball Star/Snowflake Schema, SCD Type 1 &amp; 2, Medallion Architecture), Git/GitHub, CI/CD</div>

  <h2>Professional Experience</h2>
  {exp_html}

  <h2>Education</h2>
  <p><strong>{edu['degree']}</strong> &mdash; {edu['institution']}, {edu['location']} ({edu['dates']})</p>

  <h2>Certifications</h2>
  <ul>{certs_html}</ul>
</body>
</html>"""


def build_docx(data: dict) -> None:
    doc = Document()
    doc.add_heading(data["name"], level=0)
    doc.add_paragraph("Data Engineer | 3+ Years Experience | PySpark, SQL, AWS, Databricks, Snowflake, dbt & Airflow")
    doc.add_paragraph(f"{data['email']} | {data['phone']} | {data['location']}")
    doc.add_heading("PROFESSIONAL SUMMARY", level=1)
    doc.add_paragraph(
        "Results-driven Data Engineer with 3+ years of hands-on experience architecting, operating, and scaling "
        "distributed big data pipelines and dimensional models processing billions of rows across AWS and Cloud Lakehouse platforms."
    )
    doc.add_heading("TECHNICAL SKILLS", level=1)
    doc.add_paragraph(", ".join(data["skills"]))
    doc.add_heading("PROFESSIONAL EXPERIENCE", level=1)
    for e in data["experience"]:
        doc.add_heading(f"{e['role']} — {e['company']} ({e['dates']})", level=2)
        for b in e["bullets"]:
            doc.add_paragraph(b, style="List Bullet")
    doc.add_heading("EDUCATION", level=1)
    edu = data["education"]
    doc.add_paragraph(f"{edu['degree']} — {edu['institution']} ({edu['dates']})")
    doc.add_heading("CERTIFICATES", level=1)
    for c in data.get("certificates", []):
        doc.add_paragraph(c, style="List Bullet")
    doc.save(DOCX_PATH)


async def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    data = json.loads(MASTER_JSON.read_text(encoding="utf-8"))
    html = build_html(data)
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        page = await browser.new_page()
        await page.set_content(html, wait_until="load")
        await page.pdf(path=str(PDF_PATH), format="A4", print_background=True)
        await browser.close()
    build_docx(data)
    print(f"[OK] Generated {PDF_PATH} and {DOCX_PATH}")


if __name__ == "__main__":
    asyncio.run(main())
