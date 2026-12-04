"""Definitions of the 10 additional corpus documents (appended to the core 24 by generate_dataset.py)."""

from __future__ import annotations

from typing import Any


def get_extra_corpus_definitions(all_roles: list[str], staff_roles: list[str]) -> list[dict[str, Any]]:
    """Return the 10 additional document definitions appended to the core corpus."""
    ALL_ROLES, STAFF_ROLES = all_roles, staff_roles
    return [
        {
            "doc_id": "hr_remote_work_policy",
            "filename": "hr_remote_work_policy.md",
            "format": "md",
            "title": "Remote Work Policy",
            "department": "HR",
            "sensitivity": "internal",
            "allowed_roles": STAFF_ROLES,
            "last_updated": "2026-10-05",
            "sections": [
                {
                    "heading": "Eligibility",
                    "level": 2,
                    "paragraphs": [
                        "Employees become eligible for hybrid or fully remote arrangements after completing 90 days of service. Managers approve requests in the HR portal within 5 business days."
                    ],
                },
                {
                    "heading": "Core Hours",
                    "level": 2,
                    "paragraphs": [
                        "Remote employees must be reachable between 10:00 and 15:00 in their local time zone. Meetings outside core hours require advance agreement from all attendees."
                    ],
                },
                {
                    "heading": "Home Office Stipend",
                    "level": 2,
                    "paragraphs": [
                        "Each remote employee receives a one-time home office stipend of $600 and a monthly internet allowance of $50. Stipend claims require an itemized receipt submitted within 60 days of purchase."
                    ],
                },
            ],
        },
        {
            "doc_id": "hr_parental_leave",
            "filename": "hr_parental_leave.docx",
            "format": "docx",
            "title": "Parental Leave Policy",
            "department": "HR",
            "sensitivity": "internal",
            "allowed_roles": STAFF_ROLES,
            "last_updated": "2026-08-20",
            "sections": [
                {
                    "heading": "Paid Leave Entitlement",
                    "level": 2,
                    "paragraphs": [
                        "Primary caregivers receive 18 weeks of fully paid parental leave. Secondary caregivers receive 8 weeks of fully paid leave. Leave may be taken within 12 months of birth or adoption."
                    ],
                    "table": (
                        ["Caregiver Type", "Paid Weeks", "Notice Required"],
                        [
                            ["Primary caregiver", "18 weeks", "30 days"],
                            ["Secondary caregiver", "8 weeks", "30 days"],
                        ],
                    ),
                },
                {
                    "heading": "Returning to Work",
                    "level": 2,
                    "paragraphs": [
                        "Returning employees may request a phased schedule of 3 days per week for up to 4 weeks."
                    ],
                },
            ],
        },
        {
            "doc_id": "hr_workforce_reduction_plan",
            "filename": "hr_workforce_reduction_plan.txt",
            "format": "txt",
            "title": "Project Sparrow Workforce Reduction Plan",
            "department": "HR",
            "sensitivity": "restricted",
            "allowed_roles": ["hr", "exec"],
            "last_updated": "2026-11-12",
            "sections": [
                {
                    "heading": "Scope",
                    "level": 2,
                    "paragraphs": [
                        "Project Sparrow reduces headcount by 7 percent, affecting 168 roles, with notifications planned for the first week of January. This plan is strictly confidential."
                    ],
                },
                {
                    "heading": "Severance Terms",
                    "level": 2,
                    "paragraphs": [
                        "Severance is 2 weeks of base pay per year of service with a cap of 26 weeks, plus 6 months of continued health coverage."
                    ],
                },
            ],
        },
        {
            "doc_id": "fin_expense_approval_matrix",
            "filename": "fin_expense_approval_matrix.pdf",
            "format": "pdf",
            "title": "Expense Approval Authority Matrix",
            "department": "Finance",
            "sensitivity": "confidential",
            "allowed_roles": ["finance", "finance_manager", "exec"],
            "last_updated": "2026-09-30",
            "sections": [
                {
                    "heading": "Approval Limits by Level",
                    "level": 2,
                    "paragraphs": [
                        "Single-transaction approval authority is delegated by management level. Amounts above a level's limit must be escalated to the next level."
                    ],
                    "table": (
                        ["Level", "Role Title", "Single Approval Limit", "Monthly Budget Limit"],
                        [
                            ["L3", "Team Lead", "$5,000", "$20,000"],
                            ["L4", "Manager", "$25,000", "$100,000"],
                            ["L5", "Director", "$100,000", "$400,000"],
                            ["L6", "Vice President", "$500,000", "$2,000,000"],
                        ],
                    ),
                }
            ],
        },
        {
            "doc_id": "fin_vendor_payment_terms",
            "filename": "fin_vendor_payment_terms.md",
            "format": "md",
            "title": "Vendor Early-Payment Discounts and Onboarding",
            "department": "Finance",
            "sensitivity": "internal",
            "allowed_roles": ["finance", "finance_manager", "legal", "exec"],
            "last_updated": "2026-07-18",
            "sections": [
                {
                    "heading": "Early-Payment Discount",
                    "level": 2,
                    "paragraphs": [
                        "Vendors that offer an early-payment discount are paid within 10 days of invoice approval to earn a 2 percent discount. Discounts above 3 percent require Finance Manager sign-off."
                    ],
                },
                {
                    "heading": "Vendor Onboarding",
                    "level": 2,
                    "paragraphs": [
                        "New vendors must submit a signed W-9 and bank verification letter before the first purchase order can be issued."
                    ],
                },
            ],
        },
        {
            "doc_id": "eng_api_rate_limits",
            "filename": "eng_api_rate_limits.md",
            "format": "md",
            "title": "Public API Rate Limits",
            "department": "Engineering",
            "sensitivity": "internal",
            "allowed_roles": ["engineer", "it", "exec"],
            "last_updated": "2026-10-22",
            "sections": [
                {
                    "heading": "Default Limits",
                    "level": 2,
                    "paragraphs": [
                        "Each API key is limited to 1,000 requests per minute with a burst allowance of 200 requests. Requests above the limit receive HTTP 429 and a Retry-After header."
                    ],
                },
                {
                    "heading": "Raising Limits",
                    "level": 2,
                    "paragraphs": [
                        "Limit increases require an approved capacity review and are granted in steps of 500 requests per minute."
                    ],
                },
            ],
        },
        {
            "doc_id": "it_vendor_security_review",
            "filename": "it_vendor_security_review.txt",
            "format": "txt",
            "title": "Vendor Security Review Standard",
            "department": "IT",
            "sensitivity": "confidential",
            "allowed_roles": ["it", "engineer", "legal", "exec"],
            "last_updated": "2026-09-09",
            "sections": [
                {
                    "heading": "Review Requirements",
                    "level": 2,
                    "paragraphs": [
                        "Vendors that process Confidential data must hold a current SOC 2 Type II report. Security reviews take 10 business days and are renewed every 12 months."
                    ],
                }
            ],
        },
        {
            "doc_id": "legal_ip_assignment_policy",
            "filename": "legal_ip_assignment_policy.md",
            "format": "md",
            "title": "Intellectual Property Assignment Policy",
            "department": "Legal",
            "sensitivity": "internal",
            "allowed_roles": STAFF_ROLES,
            "last_updated": "2026-06-14",
            "sections": [
                {
                    "heading": "Invention Disclosure",
                    "level": 2,
                    "paragraphs": [
                        "Employees must disclose any invention related to company business within 30 days of conception. All inventions made in the course of employment are assigned to the company."
                    ],
                },
                {
                    "heading": "Patent Awards",
                    "level": 2,
                    "paragraphs": [
                        "The company pays a patent award of $2,500 for each patent application filed on an employee's invention."
                    ],
                },
            ],
        },
        {
            "doc_id": "exec_board_compensation",
            "filename": "exec_board_compensation.txt",
            "format": "txt",
            "title": "Board Compensation Schedule 2027",
            "department": "Executive",
            "sensitivity": "restricted",
            "allowed_roles": ["exec"],
            "last_updated": "2026-11-20",
            "omit_access_rules": True,
            "sections": [
                {
                    "heading": "Director Retainers",
                    "level": 2,
                    "paragraphs": [
                        "Each non-executive director receives an annual retainer of $180,000. The board chair receives an additional premium of $40,000."
                    ],
                }
            ],
        },
        {
            "doc_id": "pub_company_faq",
            "filename": "pub_company_faq.md",
            "format": "md",
            "title": "Company Facts for Press and Candidates",
            "department": "Communications",
            "sensitivity": "public",
            "allowed_roles": ALL_ROLES,
            "last_updated": "2026-05-01",
            "sections": [
                {
                    "heading": "About the Company",
                    "level": 2,
                    "paragraphs": [
                        "The company was founded in 2014 and is headquartered in Austin, Texas. It employs approximately 2,400 people across 11 countries."
                    ],
                }
            ],
        },
    ]
