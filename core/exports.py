"""CSV and Excel (XLSX) export helpers."""

import csv
import io

from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

XLSX_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _stamp():
    return timezone.localtime().strftime("%Y%m%d_%H%M")


def _style_sheet(sheet, header_count):
    header_fill = PatternFill("solid", fgColor="1F3A5F")
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = header_fill
        cell.alignment = Alignment(vertical="center")
    sheet.freeze_panes = "A2"
    for index in range(1, header_count + 1):
        letter = get_column_letter(index)
        width = max(len(str(c.value or "")) for c in sheet[letter][:200])
        sheet.column_dimensions[letter].width = min(max(12, width + 2), 60)


def table_response(filename_base, headers, rows, file_format="csv", sheet_title="Data"):
    if file_format == "xlsx":
        return workbook_response(filename_base, [(sheet_title, headers, rows)])

    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(headers)
    for row in rows:
        writer.writerow(["" if v is None else v for v in row])
    response = HttpResponse("﻿" + buffer.getvalue(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename_base}_{_stamp()}.csv"'
    return response


def workbook_response(filename_base, sheets):
    """sheets = [(title, headers, rows), ...]"""
    workbook = Workbook()
    workbook.remove(workbook.active)
    for title, headers, rows in sheets:
        sheet = workbook.create_sheet(title=title[:31])
        sheet.append(headers)
        for row in rows:
            sheet.append(["" if v is None else v for v in row])
        _style_sheet(sheet, len(headers))
    buffer = io.BytesIO()
    workbook.save(buffer)
    response = HttpResponse(buffer.getvalue(), content_type=XLSX_TYPE)
    response["Content-Disposition"] = f'attachment; filename="{filename_base}_{_stamp()}.xlsx"'
    return response


COMPANY_EXPORT_HEADERS = [
    "Name", "Registration number", "Industry", "Country", "State/region", "Contact person",
    "Email", "Phone", "Status", "Assigned analyst", "Open activities", "Overdue activities",
    "Created", "Updated",
]


def company_rows(companies):
    for c in companies:
        yield [
            c.name, c.registration_number, c.get_industry_display(), c.country, c.state,
            c.contact_person, c.email, c.phone, c.get_status_display(),
            str(c.assigned_analyst) if c.assigned_analyst else "",
            getattr(c, "open_count", ""), getattr(c, "overdue_count", ""),
            timezone.localtime(c.created_at).strftime("%Y-%m-%d"),
            timezone.localtime(c.updated_at).strftime("%Y-%m-%d"),
        ]


ACTIVITY_EXPORT_HEADERS = [
    "ID", "Company", "Registration number", "Activity type", "Category", "Assigned to",
    "Start date", "Due date", "Completion date", "Priority", "Status", "Deadline",
    "Frequency", "Reminder", "Notes",
]


def activity_rows(activities):
    for a in activities:
        yield [
            a.pk, a.company.name, a.company.registration_number, a.activity_type.name,
            a.activity_type.get_category_display(), str(a.assigned_to) if a.assigned_to else "",
            a.start_date.isoformat(), a.due_date.isoformat(),
            a.completion_date.isoformat() if a.completion_date else "",
            a.get_priority_display(), a.get_status_display(), a.deadline_label,
            a.get_frequency_display(), a.get_reminder_status_display(), a.notes,
        ]
