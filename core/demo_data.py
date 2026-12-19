"""
Fictional demo data for ComplyTrack.

Every company, person, email, phone and registration number here is made up.
Emails use the reserved ".example" domain. Dates are calculated from the day
the seed command runs, so the demo always has overdue, due-today, upcoming
and completed work.
"""

import csv
import io
import struct
import zlib
from datetime import timedelta
from pathlib import Path

DEMO_PASSWORDS = {
    "admin": "Admin@12345",
    "analyst": "Analyst@12345",
    "viewer": "Viewer@12345",
}

USERS = [
    # username, first, last, role, job title
    ("admin", "Aditi", "Sharma", "admin", "Compliance Manager"),
    ("analyst1", "Rohan", "Mehta", "analyst", "Compliance Analyst"),
    ("analyst2", "Sneha", "Kulkarni", "analyst", "Senior Compliance Analyst"),
    ("analyst3", "Arjun", "Pillai", "analyst", "Compliance Analyst"),
    ("viewer", "Neha", "Joshi", "viewer", "Internal Auditor"),
]

ACTIVITY_TYPES = [
    # name, category, frequency, custom days, reminder days, required docs, description
    ("Company Registration", "registration", "one_time", None, 14, ["certificate"],
     "Incorporate or register the entity with the (fictional) registrar."),
    ("Annual Return Filing", "filing", "yearly", None, 30, ["filing_receipt", "financials"],
     "File the yearly statutory return with financial statements."),
    ("Trade Licence Renewal", "licensing", "yearly", None, 45, ["licence"],
     "Renew the trade / operating licence before it expires."),
    ("Periodic KYC Review", "kyc", "yearly", None, 21, ["kyc"],
     "Refresh KYC details of directors and beneficial owners."),
    ("GST Return Filing", "tax", "monthly", None, 5, ["filing_receipt"],
     "Monthly indirect tax return (demo)."),
    ("Quarterly Regulatory Report", "regulatory", "quarterly", None, 10, ["report"],
     "Quarterly report to the (fictional) sector regulator."),
    ("Document Verification", "verification", "one_time", None, 7, [],
     "Verify submitted documents against original records."),
    ("Internal Compliance Review", "internal", "half_yearly", None, 14, ["report"],
     "Half-yearly internal review of policies and controls."),
    ("Data Protection Audit", "internal", "custom", 120, 14, ["report"],
     "Privacy and data protection controls check every 120 days."),
]

COMPANIES = [
    # name, registration no., industry, country, state, contact, analyst, status
    ("Bluepeak Logistics Pvt Ltd", "REG-IN-2019-0101", "logistics", "India", "Maharashtra", "Kiran Desai", "analyst1", "active"),
    ("Orchid Health Clinics Pvt Ltd", "REG-IN-2018-0102", "healthcare", "India", "Karnataka", "Dr. Leena Rao", "analyst1", "active"),
    ("Silverline Fintech Solutions Pvt Ltd", "REG-IN-2020-0103", "fintech", "India", "Delhi", "Vikram Bhatia", "analyst2", "active"),
    ("Greenleaf Agro Industries Ltd", "REG-IN-2017-0104", "manufacturing", "India", "Gujarat", "Hetal Patel", "analyst2", "active"),
    ("Nimbus Trading FZE", "REG-AE-2021-0105", "retail", "United Arab Emirates", "Dubai", "Omar Haddad", "analyst3", "active"),
    ("Quartz Data Systems Pte Ltd", "REG-SG-2020-0106", "technology", "Singapore", "Central Region", "Mei Lin Tan", "analyst3", "active"),
    ("Tidewater Telecom Services LLP", "REG-IN-2022-0107", "telecom", "India", "Tamil Nadu", "Suresh Iyer", "analyst1", "active"),
    ("Kestrel Energy Partners Ltd", "REG-UK-2019-0108", "energy", "United Kingdom", "England", "Hannah Clarke", "analyst2", "active"),
    ("Lotus Learning Academy Pvt Ltd", "REG-IN-2016-0109", "education", "India", "Telangana", "Ravi Shankar", "analyst3", "active"),
    ("Zephyr Retail Ventures Pvt Ltd", "REG-IN-2021-0110", "retail", "India", "West Bengal", "Ananya Sen", "analyst1", "active"),
    ("Harborline Payments Inc", "REG-US-2018-0111", "banking", "United States", "Delaware", "Daniel Brooks", "analyst2", "active"),
    ("Cobalt Pharma Distributors Pvt Ltd", "REG-IN-2023-0112", "healthcare", "India", "Punjab", "Gurpreet Sandhu", None, "inactive"),
    ("Saffron Hospitality Group Ltd", "REG-IN-2015-0113", "other", "India", "Goa", "Maria Fernandes", "analyst3", "suspended"),
]

# (company index, activity type name, due offset in days, kind, priority, status, extra)
#   kind: open | completed | expired
#   extra (completed): days completed before (+) or after (-) the due date
ACTIVITIES = [
    # ---- Overdue (open, due date in the past) ----
    (0, "GST Return Filing", -6, "open", "high", "in_progress", None),
    (2, "Quarterly Regulatory Report", -12, "open", "critical", "not_started", None),
    (4, "Trade Licence Renewal", -3, "open", "critical", "submitted", None),
    (7, "Periodic KYC Review", -20, "open", "medium", "rejected", None),
    (10, "Annual Return Filing", -9, "open", "high", "in_progress", None),
    (12, "Trade Licence Renewal", -35, "open", "high", "not_started", None),
    # ---- Due today ----
    (1, "GST Return Filing", 0, "open", "high", "in_progress", None),
    (5, "Document Verification", 0, "open", "medium", "not_started", None),
    (9, "Quarterly Regulatory Report", 0, "open", "critical", "submitted", None),
    # ---- Due in the next 7 days ----
    (3, "GST Return Filing", 2, "open", "medium", "in_progress", None),
    (6, "Trade Licence Renewal", 4, "open", "critical", "not_started", None),
    (8, "Periodic KYC Review", 5, "open", "medium", "in_progress", None),
    (2, "GST Return Filing", 6, "open", "high", "not_started", None),
    (0, "Internal Compliance Review", 7, "open", "low", "not_started", None),
    # ---- Later ----
    (3, "Annual Return Filing", 18, "open", "high", "not_started", None),
    (5, "Data Protection Audit", 25, "open", "medium", "not_started", None),
    (7, "Quarterly Regulatory Report", 32, "open", "high", "not_started", None),
    (9, "Trade Licence Renewal", 45, "open", "medium", "not_started", None),
    (10, "Periodic KYC Review", 60, "open", "low", "not_started", None),
    (1, "Annual Return Filing", 75, "open", "medium", "not_started", None),
    (6, "Company Registration", 14, "open", "high", "in_progress", None),
    (8, "Internal Compliance Review", 90, "open", "low", "not_started", None),
    # ---- Completed / approved (spread over 6 months for the trend chart) ----
    (0, "GST Return Filing", -36, "completed", "high", "completed", 2),
    (1, "Trade Licence Renewal", -15, "completed", "critical", "approved", 5),
    (2, "Periodic KYC Review", -48, "completed", "medium", "completed", -4),
    (3, "Quarterly Regulatory Report", -62, "completed", "high", "approved", 1),
    (4, "Annual Return Filing", -80, "completed", "high", "completed", 7),
    (5, "Internal Compliance Review", -100, "completed", "medium", "completed", -6),
    (6, "Document Verification", -5, "completed", "low", "completed", 1),
    (7, "Annual Return Filing", -130, "completed", "high", "approved", 3),
    (8, "GST Return Filing", -25, "completed", "medium", "completed", 0),
    (9, "Periodic KYC Review", -150, "completed", "medium", "completed", -2),
    (10, "Quarterly Regulatory Report", -40, "completed", "critical", "approved", 4),
    (11, "Company Registration", -170, "completed", "high", "completed", 10),
    (3, "Document Verification", -1, "completed", "medium", "completed", 1),
    # ---- Expired ----
    (11, "Trade Licence Renewal", -45, "expired", "high", "expired", None),
    (12, "Periodic KYC Review", -70, "expired", "medium", "expired", None),
]

NOTES = {
    0: ["Waiting for sales register from the client's accounts team.",
        "Draft return prepared; reconciliation difference of INR 4,200 under review."],
    1: ["Regulator template changed this quarter - checking new fields."],
    2: ["Application submitted on the (fictional) licensing portal. Acknowledgement awaited."],
    3: ["Rejected: director address proof older than 3 months. New proof requested."],
    9: ["Licence renewal fee paid. Upload of fire safety certificate pending."],
}

DOCUMENTS = [
    # activity index (or None), company index, filename, doc type, name, expiry offset days
    (23, 1, "orchid_trade_licence_2025.pdf", "licence", "Trade Licence - Orchid Health Clinics", 20),
    (26, 4, "nimbus_annual_return_receipt.pdf", "filing_receipt", "Annual Return Acknowledgement", None),
    (26, 4, "nimbus_financial_statements.xlsx", "financials", "Financial Statements FY (demo)", None),
    (33, 11, "cobalt_registration_certificate.pdf", "certificate", "Certificate of Registration", None),
    (24, 2, "silverline_director_kyc.png", "kyc", "Director KYC - Silverline Fintech", 12),
    (25, 3, "greenleaf_regulatory_report_q.csv", "report", "Quarterly Regulatory Report", None),
    (None, 7, "kestrel_operating_licence.pdf", "licence", "Operating Licence - Kestrel Energy", 28),
    (2, 4, "nimbus_licence_application.pdf", "licence", "Licence Renewal Application", None),
]


# ---------------------------------------------------------------------------
# Tiny file generators (no extra libraries needed)
# ---------------------------------------------------------------------------

def make_pdf(title, lines):
    """Build a small, valid one-page PDF with text."""
    def esc(text):
        return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")

    content = ["BT", "/F1 18 Tf", "72 770 Td", f"({esc(title)}) Tj", "/F1 11 Tf", "0 -32 Td"]
    for line in lines:
        content += [f"({esc(line)}) Tj", "0 -18 Td"]
    content += ["/F1 8 Tf", "0 -30 Td", "(ComplyTrack portfolio demo - fictional document, not a real record.) Tj", "ET"]
    stream = "\n".join(content).encode("latin-1")

    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        b"/Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(f"{number} 0 obj\n".encode() + body + b"\nendobj\n")
    xref = out.tell()
    out.write(f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode())
    for offset in offsets:
        out.write(f"{offset:010d} 00000 n \n".encode())
    out.write(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return out.getvalue()


def make_png(width=320, height=200, color=(47, 95, 208)):
    """Solid-colour PNG with a lighter band - enough for a demo 'scan'."""
    rows = []
    for y in range(height):
        shade = color if 40 < y < 160 else (235, 240, 250)
        rows.append(b"\x00" + bytes(shade) * width)
    raw = zlib.compress(b"".join(rows), 9)

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


def make_xlsx(rows):
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Demo"
    for row in rows:
        sheet.append(row)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


def make_csv(rows):
    buffer = io.StringIO()
    csv.writer(buffer).writerows(rows)
    return buffer.getvalue().encode("utf-8")


def sample_file_bytes(filename, title):
    suffix = Path(filename).suffix.lower()
    if suffix == ".pdf":
        return make_pdf(title, [
            "Issued to: fictional company (demo data)",
            f"Document: {title}",
            "Reference: DEMO-" + str(zlib.crc32(filename.encode()) % 100000).zfill(5),
            "Status: Valid for demonstration only",
        ])
    if suffix == ".png":
        return make_png()
    if suffix == ".xlsx":
        return make_xlsx([["Line item", "Amount (demo)"], ["Revenue", 1250000], ["Expenses", 980000], ["Profit", 270000]])
    if suffix == ".csv":
        return make_csv([["metric", "value"], ["complaints_received", 4], ["complaints_resolved", 4], ["incidents", 0]])
    return b"demo"


def write_sample_files(base_dir, today):
    """Create sample_data/ (documents + import CSVs) for the README and manual testing."""
    base_dir = Path(base_dir)
    docs_dir = base_dir / "documents"
    docs_dir.mkdir(parents=True, exist_ok=True)
    for _, _, filename, _, title, _ in DOCUMENTS:
        (docs_dir / filename).write_bytes(sample_file_bytes(filename, title))

    # Invalid file for testing upload validation
    (docs_dir / "fake_invoice_not_really_pdf.pdf").write_bytes(b"This is plain text pretending to be a PDF.")

    (base_dir / "import_companies_sample.csv").write_bytes(make_csv([
        ["name", "registration_number", "industry", "country", "state", "contact_person", "email", "phone", "status", "assigned_analyst_username"],
        ["Amberly Foods Pvt Ltd", "REG-IN-2024-0201", "Manufacturing", "India", "Kerala", "Joseph Mathew", "compliance@amberly.example", "+91 484 555 0201", "Active", "analyst1"],
        ["Brightpath Couriers LLP", "REG-IN-2024-0202", "logistics", "India", "Rajasthan", "Pooja Rathore", "ops@brightpath.example", "+91 141 555 0202", "active", "analyst2"],
        ["Crestview Analytics Pte Ltd", "REG-SG-2024-0203", "technology", "Singapore", "Central Region", "Wei Jie Lim", "legal@crestview.example", "+65 5550 0203", "Active", "analyst3"],
    ]))
    (base_dir / "import_companies_with_errors.csv").write_bytes(make_csv([
        ["name", "registration_number", "industry", "country", "state", "contact_person", "email", "phone", "status", "assigned_analyst_username"],
        ["Duplicate Of Bluepeak", "REG-IN-2019-0101", "logistics", "India", "", "", "", "", "active", ""],
        ["", "REG-IN-2024-0299", "retail", "India", "", "", "not-an-email", "", "active", ""],
        ["Unknown Industry Co", "REG-IN-2024-0298", "space mining", "", "", "", "", "", "sleeping", "nobody"],
    ]))
    due1 = (today + timedelta(days=40)).isoformat()
    due2 = (today + timedelta(days=55)).isoformat()
    (base_dir / "import_activities_sample.csv").write_bytes(make_csv([
        ["company_registration_number", "activity_type", "assigned_to_username", "start_date", "due_date", "priority", "status", "completion_date", "frequency", "notes"],
        ["REG-IN-2019-0101", "Annual Return Filing", "analyst1", today.isoformat(), due1, "High", "Not Started", "", "Yearly", "Imported from sample CSV"],
        ["REG-SG-2020-0106", "Trade Licence Renewal", "analyst3", today.isoformat(), due2, "critical", "not_started", "", "", ""],
    ]))
    (base_dir / "import_activities_with_errors.csv").write_bytes(make_csv([
        ["company_registration_number", "activity_type", "assigned_to_username", "start_date", "due_date", "priority", "status", "completion_date", "frequency", "notes"],
        ["REG-XX-0000", "Annual Return Filing", "analyst1", "2026-01-10", "2026-02-10", "high", "not_started", "", "", "unknown company"],
        ["REG-IN-2019-0101", "Moon Licence", "analyst1", "2026-01-10", "2026-02-10", "high", "not_started", "", "", "unknown type"],
        ["REG-IN-2019-0101", "Annual Return Filing", "analyst1", "2026-03-10", "2026-02-10", "urgent", "completed", "", "", "due before start, bad priority, no completion date"],
        ["REG-IN-2019-0101", "GST Return Filing", "ghost_user", "10/13/2026", "2026-02-10", "low", "not_started", "", "", "bad date and user"],
    ]))
