"""Generate the 34-document synthetic company corpus across PDF, DOCX, MD, and TXT formats."""

from __future__ import annotations

import json
import logging
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from docx import Document as DocxDocument
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from scripts.cli import build_parser, configure_logging
from scripts.extra_corpus import get_extra_corpus_definitions

logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parent.parent
DOCS_DIR = ROOT_DIR / "data" / "documents"

ALL_ROLES = [
    "intern",
    "employee",
    "engineer",
    "hr",
    "finance",
    "finance_manager",
    "legal",
    "it",
    "exec",
]

STAFF_ROLES = [
    "employee",
    "engineer",
    "hr",
    "finance",
    "finance_manager",
    "legal",
    "it",
    "exec",
]


def _write_markdown_or_txt(path: Path, title: str, sections: list[dict[str, Any]], is_markdown: bool) -> None:
    """Render sections as Markdown (``#`` headings, pipe tables) or plain text."""
    lines: list[str] = []
    if is_markdown:
        lines.append(f"# {title}\n")
    else:
        lines.append(f"{title}\n{'=' * len(title)}\n")

    for sec in sections:
        heading = sec["heading"]
        level = sec.get("level", 2)
        if is_markdown:
            lines.append(f"{'#' * level} {heading}\n")
        else:
            underline = "-" * len(heading)
            lines.append(f"{heading}\n{underline}\n")

        for para in sec.get("paragraphs", []):
            lines.append(f"{para}\n")

        if "bullets" in sec:
            for b in sec["bullets"]:
                lines.append(f"- {b}")
            lines.append("")

        if "table" in sec:
            headers, rows = sec["table"]
            if is_markdown:
                lines.append("| " + " | ".join(headers) + " |")
                lines.append("| " + " | ".join(["---"] * len(headers)) + " |")
                for row in rows:
                    lines.append("| " + " | ".join(row) + " |")
                lines.append("")
            else:
                lines.append("\t".join(headers))
                for row in rows:
                    lines.append("\t".join(row))
                lines.append("")

    path.write_text("\n".join(lines).strip() + "\n", encoding="utf-8")


def _write_docx(path: Path, title: str, sections: list[dict[str, Any]]) -> None:
    """Render sections as a Word document with headings and tables."""
    doc = DocxDocument()
    doc.add_heading(title, level=1)

    for sec in sections:
        level = min(max(sec.get("level", 2), 1), 4)
        doc.add_heading(sec["heading"], level=level)

        for para in sec.get("paragraphs", []):
            doc.add_paragraph(para)

        for b in sec.get("bullets", []):
            doc.add_paragraph(b, style="List Bullet")

        if "table" in sec:
            headers, rows = sec["table"]
            table = doc.add_table(rows=1 + len(rows), cols=len(headers))
            table.style = "Table Grid"
            for col_idx, header in enumerate(headers):
                table.rows[0].cells[col_idx].text = header
            for row_idx, row in enumerate(rows, start=1):
                for col_idx, value in enumerate(row):
                    table.rows[row_idx].cells[col_idx].text = value

    doc.save(str(path))


def _write_pdf(path: Path, title: str, sections: list[dict[str, Any]]) -> None:
    """Render sections as a PDF with headings, paragraphs and tables."""
    styles = getSampleStyleSheet()
    title_style = ParagraphStyle("DocTitle", parent=styles["Heading1"], fontSize=16, spaceAfter=10)
    h2_style = ParagraphStyle("SectionH2", parent=styles["Heading2"], fontSize=12, spaceBefore=10, spaceAfter=4)
    h3_style = ParagraphStyle("SectionH3", parent=styles["Heading3"], fontSize=10.5, spaceBefore=8, spaceAfter=3)
    body_style = ParagraphStyle("Body", parent=styles["BodyText"], fontSize=9.5, leading=13, spaceAfter=6)

    story: list[Any] = [Paragraph(f"# {title}", title_style), Spacer(1, 6)]

    for sec in sections:
        level = sec.get("level", 2)
        prefix = "##" if level <= 2 else "###"
        style = h2_style if level <= 2 else h3_style
        story.append(Paragraph(f"{prefix} {sec['heading']}", style))

        for para in sec.get("paragraphs", []):
            story.append(Paragraph(para, body_style))

        for b in sec.get("bullets", []):
            story.append(Paragraph(f"- {b}", body_style))

        if "table" in sec:
            headers, rows = sec["table"]
            data = [headers] + rows
            col_count = len(headers)
            col_width = 460.0 / max(col_count, 1)
            table = Table(data, colWidths=[col_width] * col_count, repeatRows=1)
            table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1F3A5F")),
                        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
                        ("GRID", (0, 0), (-1, -1), 0.5, colors.grey),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                        ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ]
                )
            )
            story.append(Spacer(1, 4))
            story.append(table)
            story.append(Spacer(1, 8))

    pdf = SimpleDocTemplate(str(path), pagesize=letter, title=title)
    pdf.build(story)


def get_corpus_definitions() -> list[dict[str, Any]]:
    """Return all 34 document definitions (core plus extra)."""
    return _core_corpus_definitions() + get_extra_corpus_definitions(ALL_ROLES, STAFF_ROLES)


def _core_corpus_definitions() -> list[dict[str, Any]]:
    """Return the original 24 document definitions."""
    return [
        # ---------------- HR (5 docs) ----------------
        {
            "doc_id": "hr_travel_policy",
            "filename": "hr_travel_policy.md",
            "format": "md",
            "title": "Travel and Expense Policy",
            "department": "HR",
            "sensitivity": "internal",
            "allowed_roles": STAFF_ROLES,
            "last_updated": "2026-09-15",
            "sections": [
                {
                    "heading": "Travel Policy",
                    "level": 2,
                    "paragraphs": [
                        "This policy applies to all full-time employees travelling on approved company business. All bookings must be made through the corporate travel portal at least 7 days prior to departure whenever possible."
                    ],
                },
                {
                    "heading": "Air Travel",
                    "level": 3,
                    "paragraphs": [
                        "Domestic and international flights under 6 hours must be booked in Economy class. Flights exceeding 6 continuous hours may be booked in Premium Economy with manager approval."
                    ],
                },
                {
                    "heading": "Lodging",
                    "level": 3,
                    "paragraphs": [
                        "Standard hotel lodging is capped at $250 per night before taxes in standard cities and $350 per night in Tier-1 high-cost cities (New York, San Francisco, London, Tokyo)."
                    ],
                },
                {
                    "heading": "Meals",
                    "level": 3,
                    "paragraphs": [
                        "Employees can claim up to $75 per day for meals while travelling on business. Itemized receipts are required for any single meal expense above $25. Alcohol is not reimbursable under standard travel meals."
                    ],
                    "table": (
                        ["Meal Category", "Guideline Cap", "Receipt Required"],
                        [
                            ["Breakfast", "$18", "Above $25"],
                            ["Lunch", "$22", "Above $25"],
                            ["Dinner", "$35", "Always if >$25"],
                            ["Combined Daily Meal Limit", "$75 per day", "Itemized above $25"],
                        ],
                    ),
                },
                {
                    "heading": "Ground Transport and Mileage",
                    "level": 3,
                    "paragraphs": [
                        "Personal vehicle mileage for business travel is reimbursed at the IRS standard rate of $0.67 per mile. Standard ride-share and public transit fares between the airport, hotel, and client office are fully reimbursable."
                    ],
                },
                {
                    "heading": "Expense Submission",
                    "level": 3,
                    "paragraphs": [
                        "All travel expense reports must be submitted in Expensify within 14 calendar days of trip completion."
                    ],
                },
            ],
        },
        {
            "doc_id": "hr_intern_handbook",
            "filename": "hr_intern_handbook.md",
            "format": "md",
            "title": "Internship Program Handbook",
            "department": "HR",
            "sensitivity": "public",
            "allowed_roles": ALL_ROLES,
            "last_updated": "2026-08-01",
            "sections": [
                {
                    "heading": "Program Overview",
                    "level": 2,
                    "paragraphs": [
                        "Welcome to the 12-week summer and winter internship program. Every intern is paired with a dedicated mentor and joins a core product or infrastructure squad."
                    ],
                },
                {
                    "heading": "Equipment and Stipend",
                    "level": 2,
                    "paragraphs": [
                        "Interns receive a loaner laptop shipped 5 business days before start date plus a one-time $500 home-office stipend for ergonomic accessories."
                    ],
                },
                {
                    "heading": "Mentorship and Conversion Timeline",
                    "level": 2,
                    "paragraphs": [
                        "Midpoint feedback occurs during Week 6. Final full-time conversion interviews and calibration take place in Week 10, with return offers issued in Week 12."
                    ],
                },
            ],
        },
        {
            "doc_id": "hr_pto_benefits",
            "filename": "hr_pto_benefits.docx",
            "format": "docx",
            "title": "Paid Time Off and Benefits Guide",
            "department": "HR",
            "sensitivity": "public",
            "allowed_roles": ALL_ROLES,
            "last_updated": "2026-10-01",
            "sections": [
                {
                    "heading": "PTO Accrual Schedule",
                    "level": 2,
                    "paragraphs": [
                        "Full-time employees accrue paid time off based on tenure, up to a maximum carryover of 5 unused days into the next calendar year. Interns accrue 1 paid day off per 4 weeks worked."
                    ],
                    "table": (
                        ["Tenure Tier", "Annual PTO Days", "Max Carryover"],
                        [
                            ["0 to 2 years", "18 days", "5 days"],
                            ["3 to 5 years", "22 days", "5 days"],
                            ["6+ years", "26 days", "5 days"],
                        ],
                    ),
                },
                {
                    "heading": "Parental Leave and Wellness",
                    "level": 2,
                    "paragraphs": [
                        "All full-time employees receive 16 weeks of 100% paid parental leave following birth, adoption, or foster placement. Full-time employees also receive an annual $1,200 wellness stipend."
                    ],
                },
                {
                    "heading": "Company Holidays",
                    "level": 2,
                    "paragraphs": [
                        "The company observes 11 paid public holidays per year plus a winter recharge week between December 26 and December 31."
                    ],
                },
            ],
        },
        {
            "doc_id": "hr_comp_bands",
            "filename": "hr_comp_bands.pdf",
            "format": "pdf",
            "title": "2026 Compensation Bands and Equity Matrix",
            "department": "HR",
            "sensitivity": "confidential",
            "allowed_roles": ["hr", "finance", "finance_manager", "exec"],
            "last_updated": "2026-10-10",
            "sections": [
                {
                    "heading": "Engineering and Product Salary Bands",
                    "level": 2,
                    "paragraphs": [
                        "Compensation bands are calibrated annually against the 75th percentile of US Tier-1 technology peers. Access to band midpoints is restricted to HR, Finance, and Executive leadership."
                    ],
                    "table": (
                        ["Level", "Role Title", "Base Salary Range", "Midpoint", "Target Bonus"],
                        [
                            ["L3", "Software Engineer", "$120,000 - $148,000", "$134,000", "10%"],
                            ["L4", "Senior Engineer", "$148,000 - $182,000", "$165,000", "15%"],
                            ["L5", "Staff Engineer", "$185,000 - $225,000", "$205,000", "20%"],
                            ["L6", "Principal Engineer", "$220,000 - $270,000", "$245,000", "25%"],
                        ],
                    ),
                },
                {
                    "heading": "Annual Equity Refresh Policy",
                    "level": 2,
                    "paragraphs": [
                        "Employees rated Exceeds Expectations receive a 1.25x equity refresh multiplier vesting quarterly over 4 years with no cliff."
                    ],
                },
            ],
        },
        {
            "doc_id": "hr_exec_succession",
            "filename": "hr_exec_succession.txt",
            "format": "txt",
            "title": "Executive Succession and Retention Memo",
            "department": "HR",
            "omit_access_rules": True,  # Intentionally omitted to verify default-to-most-restrictive
            "last_updated": "2026-11-05",
            "sections": [
                {
                    "heading": "VP Succession Slate",
                    "level": 2,
                    "paragraphs": [
                        "Board-reviewed succession slate identifies two internal VP finalists for Chief Technology Officer transition planning in 2027. A $2.4 million executive retention pool has been earmarked for key leadership continuity."
                    ],
                }
            ],
        },
        # ---------------- FINANCE (5 docs) ----------------
        {
            "doc_id": "fin_q3_revenue_report",
            "filename": "fin_q3_revenue_report.pdf",
            "format": "pdf",
            "title": "Q3 2026 Revenue and Margin Report",
            "department": "Finance",
            "sensitivity": "confidential",
            "allowed_roles": ["finance", "finance_manager", "exec"],
            "last_updated": "2026-10-20",
            "sections": [
                {
                    "heading": "Q3 Financial Highlights",
                    "level": 2,
                    "paragraphs": [
                        "Total Q3 2026 revenue reached $48.6 million, representing 24% year-over-year growth. Annual Recurring Revenue (ARR) exited the quarter at $182.0 million with a 78.4% gross margin."
                    ],
                    "table": (
                        ["Metric", "Q3 2026 Actual", "YoY Change"],
                        [
                            ["Total Q3 Revenue", "$48.6 million", "+24%"],
                            ["Ending ARR", "$182.0 million", "+27%"],
                            ["Gross Margin", "78.4%", "+180 bps"],
                            ["Net Dollar Retention", "119%", "+200 bps"],
                        ],
                    ),
                },
                {
                    "heading": "Segment Revenue Breakdown",
                    "level": 2,
                    "paragraphs": [
                        "Enterprise accounts contributed $34.2 million (70.4% of Q3 revenue), while Mid-Market and SMB customers generated $14.4 million."
                    ],
                },
            ],
        },
        {
            "doc_id": "fin_procurement_sop",
            "filename": "fin_procurement_sop.md",
            "format": "md",
            "title": "Procurement and Vendor Approval Policy",
            "department": "Finance",
            "sensitivity": "internal",
            "allowed_roles": STAFF_ROLES,
            "last_updated": "2026-07-12",
            "sections": [
                {
                    "heading": "Vendor Approval Tiers",
                    "level": 2,
                    "paragraphs": [
                        "All new software and contractor engagements require a Purchase Order (PO) prior to contract signature. Standard vendor payment terms are Net-30 from invoice receipt."
                    ],
                    "table": (
                        ["Spend Tier", "Required Approvers", "Target SLA"],
                        [
                            ["Under $5,000", "Direct Cost-Center Manager", "1 business day"],
                            ["$5,000 to $25,000", "Department VP + Finance", "3 business days"],
                            ["Over $25,000", "CFO + Legal + Security Review", "7 business days"],
                        ],
                    ),
                },
                {
                    "heading": "Security Intake Requirement",
                    "level": 2,
                    "paragraphs": [
                        "Any SaaS vendor storing customer or employee data must pass an IT Security SOC 2 review before procurement sign-off."
                    ],
                },
            ],
        },
        {
            "doc_id": "fin_2027_budget_plan",
            "filename": "fin_2027_budget_plan.docx",
            "format": "docx",
            "title": "FY 2027 Departmental Budget Forecast",
            "department": "Finance",
            "sensitivity": "restricted",
            "allowed_roles": ["finance_manager", "exec"],
            "last_updated": "2026-11-12",
            "sections": [
                {
                    "heading": "FY 2027 Operating Allocations",
                    "level": 2,
                    "paragraphs": [
                        "The preliminary FY 2027 operating plan allocates $9.2 million to Engineering cloud infrastructure and caps net new R&D hiring at 42 headcount."
                    ],
                    "table": (
                        ["Department / Initiative", "FY 2027 Allocation", "Headcount Cap"],
                        [
                            ["Engineering Cloud Infra", "$9.2 million", "N/A"],
                            ["R&D Personnel", "$24.5 million", "42 new hires"],
                            ["Marketing & Demand Gen", "$6.8 million", "8 new hires"],
                            ["Strategic M&A Reserve", "$15.0 million", "Board controlled"],
                        ],
                    ),
                },
                {
                    "heading": "Contingency Reserve",
                    "level": 2,
                    "paragraphs": [
                        "A 5% unallocated contingency buffer is held by the CFO and requires executive committee release."
                    ],
                },
            ],
        },
        {
            "doc_id": "fin_audit_controls",
            "filename": "fin_audit_controls.md",
            "format": "md",
            "title": "SOX Financial Controls and Revenue Recognition",
            "department": "Finance",
            "sensitivity": "confidential",
            "allowed_roles": ["finance", "finance_manager", "legal", "exec"],
            "last_updated": "2026-09-01",
            "sections": [
                {
                    "heading": "ASC 606 Revenue Recognition",
                    "level": 2,
                    "paragraphs": [
                        "Multi-year SaaS subscription contracts are recognized ratably over the active service period under ASC 606. Professional implementation services are separated when standalone selling price criteria are met."
                    ],
                },
                {
                    "heading": "Disbursement and Close Controls",
                    "level": 2,
                    "paragraphs": [
                        "All wire disbursements exceeding $10,000 require dual-signature treasury approval. Monthly journal entries must be reconciled and locked by business day 5 of the following month."
                    ],
                },
            ],
        },
        {
            "doc_id": "fin_corporate_card_guide",
            "filename": "fin_corporate_card_guide.txt",
            "format": "txt",
            "title": "Corporate Credit Card Usage Guidelines",
            "department": "Finance",
            "sensitivity": "internal",
            "allowed_roles": STAFF_ROLES,
            "last_updated": "2026-06-18",
            "sections": [
                {
                    "heading": "Card Limits and Eligible Spend",
                    "level": 2,
                    "paragraphs": [
                        "Standard corporate credit cards carry a $5,000 monthly spend limit, while Director-level and above cards carry a $15,000 monthly limit. Itemized receipts must be uploaded for every charge of $25 or more."
                    ],
                },
                {
                    "heading": "Prohibited Charges",
                    "level": 2,
                    "paragraphs": [
                        "Corporate cards must never be used for cash advances, gift cards, cryptocurrency, or personal subscriptions. Violations result in immediate card suspension."
                    ],
                },
            ],
        },
        # ---------------- ENGINEERING (5 docs) ----------------
        {
            "doc_id": "eng_incident_runbook",
            "filename": "eng_incident_runbook.md",
            "format": "md",
            "title": "Production Incident Response Runbook",
            "department": "Engineering",
            "sensitivity": "internal",
            "allowed_roles": ["engineer", "it", "exec"],
            "last_updated": "2026-10-28",
            "sections": [
                {
                    "heading": "Severity Classification and Response SLAs",
                    "level": 2,
                    "paragraphs": [
                        "On-call engineers classify production incidents into SEV-1, SEV-2, or SEV-3 upon PagerDuty alert acknowledgement. Statuspage must be updated every 30 minutes during active SEV-1 outages."
                    ],
                    "table": (
                        ["Severity", "Impact Definition", "Initial Response SLA", "Postmortem SLA"],
                        [
                            ["SEV-1", "Total outage or critical data loss", "15 minutes", "48 hours"],
                            ["SEV-2", "Major feature degraded for >10% users", "30 minutes", "5 business days"],
                            ["SEV-3", "Minor bug with available workaround", "4 business hours", "Optional"],
                        ],
                    ),
                },
                {
                    "heading": "Escalation and Blameless Postmortems",
                    "level": 2,
                    "paragraphs": [
                        "If a SEV-1 incident is unresolved after 45 minutes, the Incident Commander must page the VP of Engineering. Blameless postmortems are mandatory within 48 hours of SEV-1 resolution."
                    ],
                },
            ],
        },
        {
            "doc_id": "eng_deployment_guide",
            "filename": "eng_deployment_guide.docx",
            "format": "docx",
            "title": "CI/CD Deployment and Release Standards",
            "department": "Engineering",
            "sensitivity": "internal",
            "allowed_roles": ["intern", "engineer", "it", "exec"],
            "last_updated": "2026-09-22",
            "sections": [
                {
                    "heading": "Pull Request and Merge Requirements",
                    "level": 2,
                    "paragraphs": [
                        "Every production pull request requires at least 2 peer approvals, including 1 designated CODEOWNER, along with green unit and integration tests."
                    ],
                },
                {
                    "heading": "Canary Rollout and Automated Rollback",
                    "level": 2,
                    "paragraphs": [
                        "Production deployments proceed through three canary stages: 5% traffic, 25% traffic, and 100% traffic, with a 30-minute bake window at each stage. Automated rollback triggers immediately if HTTP 5xx error rate exceeds 1.0%."
                    ],
                    "table": (
                        ["Stage", "Traffic Share", "Bake Window", "Rollback Trigger"],
                        [
                            ["Canary 1", "5%", "30 minutes", "5xx > 1.0%"],
                            ["Canary 2", "25%", "30 minutes", "5xx > 1.0% or p99 > 800ms"],
                            ["Full Rollout", "100%", "Continuous monitoring", "5xx > 1.0%"],
                        ],
                    ),
                },
            ],
        },
        {
            "doc_id": "eng_architecture_overview",
            "filename": "eng_architecture_overview.pdf",
            "format": "pdf",
            "title": "Platform Microservices Architecture Overview",
            "department": "Engineering",
            "sensitivity": "public",
            "allowed_roles": ALL_ROLES,
            "last_updated": "2026-08-19",
            "sections": [
                {
                    "heading": "Core Platform Services",
                    "level": 2,
                    "paragraphs": [
                        "The platform runs on Kubernetes across four core microservices: api-gateway, auth-service, billing-engine, and search-indexer."
                    ],
                    "table": (
                        ["Service", "Primary Language", "Data Store"],
                        [
                            ["api-gateway", "Go", "Redis rate-limit cache"],
                            ["auth-service", "Python", "PostgreSQL 16"],
                            ["billing-engine", "Go", "PostgreSQL 16 + Stripe"],
                            ["search-indexer", "Python", "OpenSearch + Kafka"],
                        ],
                    ),
                },
                {
                    "heading": "Storage and Messaging Backbone",
                    "level": 2,
                    "paragraphs": [
                        "Transactional state is stored in PostgreSQL 16 with synchronous multi-AZ standby and two read replicas. Asynchronous domain events flow through Apache Kafka with a 7-day retention window."
                    ],
                },
            ],
        },
        {
            "doc_id": "eng_oncall_compensation",
            "filename": "eng_oncall_compensation.txt",
            "format": "txt",
            "title": "On-Call Rotation and Stipend Policy",
            "department": "Engineering",
            "sensitivity": "internal",
            "allowed_roles": ["engineer", "hr", "finance", "finance_manager", "exec"],
            "last_updated": "2026-07-30",
            "sections": [
                {
                    "heading": "On-Call Stipend and Comp Time",
                    "level": 2,
                    "paragraphs": [
                        "Primary on-call engineers receive a weekly stipend of $450 per 7-day rotation shift. Covering a designated public holiday grants 1 floating compensatory day off."
                    ],
                },
                {
                    "heading": "Rotation Health Rules",
                    "level": 2,
                    "paragraphs": [
                        "Every production rotation must include at least 6 qualified engineers, and no engineer may serve more than 2 consecutive weeks on-call."
                    ],
                },
            ],
        },
        {
            "doc_id": "eng_zero_day_postmortem",
            "filename": "eng_zero_day_postmortem.md",
            "format": "md",
            "title": "2026 Auth Gateway Vulnerability Postmortem",
            "department": "Engineering",
            "sensitivity": "restricted",
            "allowed_roles": ["engineer", "it", "legal", "exec"],
            "last_updated": "2026-11-18",
            "sections": [
                {
                    "heading": "Root Cause Summary",
                    "level": 2,
                    "paragraphs": [
                        "An internal security audit identified a JWT kid header path traversal defect in auth-service prior to version v4.12.3. Forensics confirmed 0 customer tenants were exploited before the emergency patch shipped within 3 hours."
                    ],
                },
                {
                    "heading": "Permanent Remediation",
                    "level": 2,
                    "paragraphs": [
                        "Added strict allowlist validation for JWKS key identifiers and deployed automated Semgrep SAST blocking rules in CI."
                    ],
                },
            ],
        },
        # ---------------- LEGAL (5 docs) ----------------
        {
            "doc_id": "legal_nda_playbook",
            "filename": "legal_nda_playbook.docx",
            "format": "docx",
            "title": "Mutual NDA Review Playbook",
            "department": "Legal",
            "sensitivity": "internal",
            "allowed_roles": [
                "employee",
                "engineer",
                "hr",
                "finance",
                "finance_manager",
                "legal",
                "exec",
            ],
            "last_updated": "2026-08-11",
            "sections": [
                {
                    "heading": "Standard NDA Parameters",
                    "level": 2,
                    "paragraphs": [
                        "Our standard Mutual NDA uses a 3-year confidentiality term from disclosure (indefinite for trade secrets) and is governed by the laws of the State of Delaware."
                    ],
                    "table": (
                        ["Clause", "Standard Position", "Escalation Required"],
                        [
                            ["Confidentiality Term", "3 years", "Below 2 years"],
                            ["Governing Law", "State of Delaware", "Non-US jurisdiction"],
                            ["Residuals Clause", "Omitted / Rejected", "Always escalate to Legal"],
                            ["Non-Solicitation", "Omitted", "Always escalate to Legal"],
                        ],
                    ),
                },
                {
                    "heading": "When to Escalate to Legal",
                    "level": 2,
                    "paragraphs": [
                        "Account executives may sign the pre-approved template without Legal review only when zero redlines are requested. Any residuals clause or non-solicitation language must be escalated to Legal."
                    ],
                },
            ],
        },
        {
            "doc_id": "legal_data_retention",
            "filename": "legal_data_retention.pdf",
            "format": "pdf",
            "title": "Global Data Retention and Deletion Schedule",
            "department": "Legal",
            "sensitivity": "public",
            "allowed_roles": ALL_ROLES,
            "last_updated": "2026-09-05",
            "sections": [
                {
                    "heading": "Retention Schedule by Record Type",
                    "level": 2,
                    "paragraphs": [
                        "Records are retained only as long as operationally or legally required and purged automatically upon expiration unless subject to an active legal hold."
                    ],
                    "table": (
                        ["Data Category", "Retention Period", "Disposal Method"],
                        [
                            ["Customer Telemetry Logs", "90 days", "Automated S3 lifecycle purge"],
                            ["Billing and Tax Records", "7 years", "Encrypted archive purge"],
                            ["HR Recruiting Candidate Records", "24 months", "ATS anonymization"],
                            ["Support Tickets", "3 years", "PII redaction"],
                        ],
                    ),
                },
                {
                    "heading": "GDPR and CCPA Erasure Requests",
                    "level": 2,
                    "paragraphs": [
                        "Verified user data erasure requests under GDPR or CCPA must be fulfilled across all primary stores and backups within 30 calendar days."
                    ],
                },
            ],
        },
        {
            "doc_id": "legal_ma_project_aurora",
            "filename": "legal_ma_project_aurora.pdf",
            "format": "pdf",
            "title": "Project Aurora Acquisition Due Diligence Brief",
            "department": "Legal",
            "sensitivity": "restricted",
            "allowed_roles": ["legal", "finance_manager", "exec"],
            "last_updated": "2026-11-20",
            "sections": [
                {
                    "heading": "Transaction Summary",
                    "level": 2,
                    "paragraphs": [
                        "Project Aurora covers the confidential proposed acquisition of NimbusVector Labs at a headline purchase price of $62 million in cash and stock, targeting Q1 2027 close."
                    ],
                },
                {
                    "heading": "Key Escrow and IP Conditions",
                    "level": 2,
                    "paragraphs": [
                        "Closing terms require a 15% purchase price indemnity escrow holdback for 18 months and full assignment of three pending vector indexing patents."
                    ],
                },
            ],
        },
        {
            "doc_id": "legal_ai_acceptable_use",
            "filename": "legal_ai_acceptable_use.md",
            "format": "md",
            "title": "Generative AI Acceptable Use Policy",
            "department": "Legal",
            "sensitivity": "public",
            "allowed_roles": ALL_ROLES,
            "last_updated": "2026-10-02",
            "sections": [
                {
                    "heading": "Approved AI Services",
                    "level": 2,
                    "paragraphs": [
                        "Employees and interns may use only enterprise-provisioned AI models operating under zero-data-retention (ZDR) agreements."
                    ],
                },
                {
                    "heading": "Prohibited Inputs and Code Review",
                    "level": 2,
                    "paragraphs": [
                        "Users must never paste unredacted customer PII, production API keys, or confidential M&A deal terms into consumer AI tools. All AI-assisted code must undergo standard human peer review prior to merge."
                    ],
                },
            ],
        },
        {
            "doc_id": "legal_litigation_hold",
            "filename": "legal_litigation_hold.txt",
            "format": "txt",
            "title": "Active Litigation Hold Notice - Case 2026-CV-419",
            "department": "Legal",
            "sensitivity": "restricted",
            "allowed_roles": ["legal", "exec"],
            "last_updated": "2026-11-10",
            "sections": [
                {
                    "heading": "Preservation Directive",
                    "level": 2,
                    "paragraphs": [
                        "Under Litigation Hold Case 2026-CV-419, all Slack messages, emails, and CRM notes from the Enterprise West sales team dated January 1 through September 30, 2026 are locked under legal preservation."
                    ],
                },
                {
                    "heading": "Custodian Obligations",
                    "level": 2,
                    "paragraphs": [
                        "Auto-deletion policies are suspended for listed custodians. Questions must be directed exclusively to counsel@acme.internal."
                    ],
                },
            ],
        },
        # ---------------- IT (4 docs) ----------------
        {
            "doc_id": "it_security_access_policy",
            "filename": "it_security_access_policy.md",
            "format": "md",
            "title": "Identity, MFA and Endpoint Security Policy",
            "department": "IT",
            "sensitivity": "public",
            "allowed_roles": ALL_ROLES,
            "last_updated": "2026-09-30",
            "sections": [
                {
                    "heading": "Multi-Factor Authentication (MFA)",
                    "level": 2,
                    "paragraphs": [
                        "All company accounts require phishing-resistant MFA via a hardware FIDO2 security key or approved TOTP authenticator app. SMS-based one-time codes are strictly prohibited."
                    ],
                },
                {
                    "heading": "Device Lock and Lost Hardware",
                    "level": 2,
                    "paragraphs": [
                        "Managed laptops must enforce FileVault or BitLocker full-disk encryption and auto-lock after 5 minutes of inactivity. A lost or stolen company laptop must be reported to IT Security within 2 hours so remote wipe can be triggered."
                    ],
                },
            ],
        },
        {
            "doc_id": "it_laptop_hardware_guide",
            "filename": "it_laptop_hardware_guide.docx",
            "format": "docx",
            "title": "Employee Hardware Provisioning and Refresh Guide",
            "department": "IT",
            "sensitivity": "internal",
            "allowed_roles": ALL_ROLES,
            "last_updated": "2026-08-25",
            "sections": [
                {
                    "heading": "Standard Workstation Specs and Refresh Cycle",
                    "level": 2,
                    "paragraphs": [
                        "Company laptops follow a 3-year hardware refresh cycle. Full-time employees may also expense up to $400 for an external monitor every 3 years."
                    ],
                    "table": (
                        ["Role Track", "Standard Hardware", "Memory", "Refresh Cycle"],
                        [
                            ["Engineering", "MacBook Pro 16-inch M4 Max", "64 GB RAM", "3 years"],
                            ["General Staff", "MacBook Pro 14-inch M4", "32 GB RAM", "3 years"],
                            ["Interns", "Loaner MacBook Air 13-inch", "24 GB RAM", "Duration of term"],
                        ],
                    ),
                }
            ],
        },
        {
            "doc_id": "it_soc2_controls",
            "filename": "it_soc2_controls.pdf",
            "format": "pdf",
            "title": "SOC 2 Type II Audit Controls Matrix",
            "department": "IT",
            "sensitivity": "confidential",
            "allowed_roles": ["it", "engineer", "legal", "exec"],
            "last_updated": "2026-10-14",
            "sections": [
                {
                    "heading": "Access Governance and Encryption",
                    "level": 2,
                    "paragraphs": [
                        "Production database encryption requires AES-256 at rest and TLS 1.3 in transit. User access reviews for production systems are completed quarterly within 10 business days of quarter start."
                    ],
                    "table": (
                        ["Control ID", "Control Area", "Frequency / Standard"],
                        [
                            ["CC6.1", "Production Access Review", "Quarterly (10 business days)"],
                            ["CC6.7", "Data Encryption", "AES-256 at rest, TLS 1.3 in transit"],
                            ["CC7.1", "External Penetration Test", "Semi-annual"],
                        ],
                    ),
                }
            ],
        },
        {
            "doc_id": "it_backup_dr_plan",
            "filename": "it_backup_dr_plan.md",
            "format": "md",
            "title": "Disaster Recovery and Backup Runbook",
            "department": "IT",
            "sensitivity": "confidential",
            "allowed_roles": ["it", "engineer", "exec"],
            "last_updated": "2026-11-01",
            "sections": [
                {
                    "heading": "Recovery Objectives and Replication",
                    "level": 2,
                    "paragraphs": [
                        "Tier-1 production databases maintain a Recovery Time Objective (RTO) of 2 hours and a Recovery Point Objective (RPO) of 15 minutes. Encrypted snapshots replicate continuously from us-east-1 to us-west-2."
                    ],
                    "table": (
                        ["Tier", "RTO Target", "RPO Target", "Failover Drill Cadence"],
                        [
                            ["Tier-1 Production DB", "2 hours", "15 minutes", "Quarterly"],
                            ["Tier-2 Internal Tools", "8 hours", "1 hour", "Semi-annual"],
                        ],
                    ),
                }
            ],
        },
    ]


def generate_dataset(output_dir: Path = DOCS_DIR) -> Path:
    """Write every corpus document plus ``manifest.json`` into ``output_dir`` and return the manifest path."""
    output_dir.mkdir(parents=True, exist_ok=True)
    corpus = get_corpus_definitions()
    manifest: list[dict[str, Any]] = []

    for doc in corpus:
        file_path = output_dir / doc["filename"]
        fmt = doc["format"]
        if fmt == "md":
            _write_markdown_or_txt(file_path, doc["title"], doc["sections"], is_markdown=True)
        elif fmt == "txt":
            _write_markdown_or_txt(file_path, doc["title"], doc["sections"], is_markdown=False)
        elif fmt == "docx":
            _write_docx(file_path, doc["title"], doc["sections"])
        elif fmt == "pdf":
            _write_pdf(file_path, doc["title"], doc["sections"])
        else:
            raise ValueError(f"Unsupported format: {fmt}")

        entry: dict[str, Any] = {
            "doc_id": doc["doc_id"],
            "filename": doc["filename"],
            "title": doc["title"],
            "department": doc["department"],
            "last_updated": doc["last_updated"],
        }
        if not doc.get("omit_access_rules", False):
            entry["sensitivity"] = doc["sensitivity"]
            entry["allowed_roles"] = doc["allowed_roles"]
        manifest.append(entry)

    manifest_path = output_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    return manifest_path


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point: ``python -m scripts.generate_dataset [--output-dir DIR]``."""
    parser = build_parser("Generate the synthetic company corpus and its manifest.")
    parser.add_argument("--output-dir", type=Path, default=DOCS_DIR, help="target folder (default: data/documents)")
    args = parser.parse_args(argv)
    configure_logging(args.verbose)
    manifest_file = generate_dataset(args.output_dir)
    logger.info("Generated %d documents and manifest at %s", len(get_corpus_definitions()), manifest_file)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
