# ComplyTrack – Compliance Activity and Deadline Tracker

ComplyTrack is a Django and MySQL web application that helps a compliance team **register companies, assign compliance activities, monitor deadlines, upload supporting documents, track progress and report on the results**, all in one place, with a full audit history.

> **Portfolio project.** Every company, person, document and compliance record in this repository is **fictional**. ComplyTrack is a *workflow-management* tool. It is **not a source of legal advice** and does not know any real regulation's deadlines.

---

## Contents

1. [Problem](#problem)
2. [Solution](#solution)
3. [Why I built it](#why-i-built-it)
4. [Main features](#main-features)
5. [Technology stack](#technology-stack)
6. [User roles](#user-roles)
7. [Database structure](#database-structure)
8. [Application workflow](#application-workflow)
9. [Windows setup](#windows-setup)
10. [Login credentials](#login-credentials)
11. [Testing](#testing)
12. [Screenshots](#screenshots)
13. [Troubleshooting](#troubleshooting)
14. [Security notes](#security-notes)
15. [Limitations](#limitations)
16. [Future improvements](#future-improvements)
17. [Resume bullet points](#resume-bullet-points)
18. [Interview explanation](#interview-explanation)

---

## Problem

Companies have many recurring obligations: registrations, annual filings, licence renewals, KYC reviews, tax returns, regulatory reports and internal reviews. Each has its own due date and frequency. When this is tracked in spreadsheets and email:

- deadlines are missed and licences or registrations expire,
- nobody knows who is responsible or what the current status is,
- supporting documents are scattered across folders,
- there is no reliable record of who changed what and when,
- managers cannot easily see overdue work or each analyst's workload.

## Solution

ComplyTrack gives the team one system where:

- **Admins** register companies, define reusable activity types and assign work to analysts.
- **Compliance Analysts** update progress, add dated notes, upload documents and complete work.
- **Viewers** (for example auditors) get read-only visibility.
- The system **calculates** due-today, upcoming, overdue and expired work from dates, so nothing depends on someone remembering to change a status.
- **Recurring** activities (monthly, quarterly, half-yearly, yearly or custom) create their next occurrence on completion, with duplicate protection.
- Every important action is written to an **audit history**.
- Dashboards, a calendar, reminders, CSV/Excel import/export and reports show the overall compliance position.

## Why I built it

In my professional work I handled compliance activities that depended on each company's type of business: which registrations, licences and filings applied, and when they were due. Most of that tracking was manual. ComplyTrack is a clean, public re-creation of that workflow using **only fictional data**, built to show how I would design such a system properly: relational data model, role-based access, date-driven automation, validation, audit history and tests.

---

## Main features

| Area | What it does |
|---|---|
| **Authentication** | Login/logout, hashed passwords (Django PBKDF2), user profile with password change, friendly 403 page. |
| **Role-based access** | Admin, Compliance Analyst and Viewer. Enforced in the backend with decorators and queryset scoping, not only hidden buttons. |
| **Companies** | Full CRUD (Admin) with name, unique registration number, industry, country, state, contact, email, phone, status (Active/Inactive/Suspended), assigned analyst and timestamps. Search and filters. Duplicate registration numbers are detected after normalising case and spaces. |
| **Activity types** | Reusable templates (registration, annual filing, licence renewal, KYC review, tax filing, regulatory report, document verification, internal review…) with category, description, default frequency, default reminder days, required document types and active/inactive status. |
| **Compliance activities** | Company, type, assignee, start/due/completion dates, priority (Low/Medium/High/Critical), status (Not Started, In Progress, Submitted, Approved, Rejected, Expired, Completed), reminder status, notes, documents and timestamps. |
| **Calculated deadlines** | Due today, upcoming (7 days), overdue and completed are **calculated** from the due date and status. *Overdue* is never a stored status. |
| **Recurring work** | Monthly, quarterly, half-yearly, yearly or custom days. Completing an activity can create the next occurrence with the correct future dates. Duplicates are prevented with a row lock, a one-to-one link and a unique database constraint. |
| **Dashboard** | Cards for total companies, active activities, due today, due in 7 days, overdue, completed this month and expiring licences/documents. Chart.js charts: by status, by category, monthly completion trend and by analyst. Most-urgent list. |
| **Calendar and deadlines** | Monthly calendar colour-coded by deadline state, with priority shown as the left border. Filters by company, analyst, category and status. Clickable items. Upcoming-deadlines page grouped by urgency. |
| **Notes and audit history** | Dated notes per activity. Audit log records created, assignee changed, status changed, due date changed, note added, document uploaded/deleted, completed, next occurrence created, reminder sent, imported and deleted, with who did it and when. History survives record deletion. |
| **Documents** | PDF, JPG, PNG, CSV and Excel. Extension, size (10 MB) and **real content** checks. Document type, company, activity, expiry date, uploaded by/at. Login-protected downloads (never public `/media/` URLs). |
| **Reminders** | In-app counts in the navbar bell (due today, 7 days, overdue, documents expiring in 30 days). Reminders page. Email reminders through Django's console backend (`Send reminders` button or `python manage.py send_reminders`), sent once per activity. |
| **Import / export** | Admin imports companies and activities from CSV or XLSX, with **row-level validation errors** and **all-or-nothing database transactions**. Downloadable templates. Filtered CSV/Excel exports of companies and activities. |
| **Reports** | Completion rate, on-time rate, overdue count, upcoming deadlines, performance by analyst, activity count by company and by category, 12-month trend. Export to a multi-sheet Excel workbook or CSV. |
| **Validation** | Due date ≥ start date (form **and** database check constraint), completion date required for Completed/Approved, completion date not in the future, duplicate company and activity detection, required-documents warning, server-side form validation everywhere. |
| **UI** | Bootstrap 5 responsive admin layout with sidebar, status/priority badges, empty states, delete confirmations, success/error messages, custom 403/404/500 pages and a mobile-friendly layout. No React. |
| **Demo data** | `seed_demo` creates 5 users, 13 companies, 9 activity types, 40 activities, notes and 8 fictional documents. Dates are calculated from the day it runs. |
| **Tests** | 74 automated tests, including the complete end-to-end workflow. |

## Technology stack

| Layer | Technology |
|---|---|
| Language | Python 3.12+ (3.12 or 3.13 recommended on Windows) |
| Framework | Django 5.2 LTS |
| Database | MySQL 8 (`mysqlclient` driver, utf8mb4) |
| Frontend | Django Templates, HTML5, CSS3, Bootstrap 5.3, Bootstrap Icons, vanilla JavaScript |
| Charts | Chart.js 4 |
| Excel / CSV | OpenPyXL + Python `csv` module |
| Email | Django console email backend (demo) |
| Testing | Django test framework (runs against MySQL) |

> **Why Django 5.2 LTS?** Django 6.x requires MySQL 8.4+. Django 5.2 LTS supports every MySQL 8.0.11+ version, which matches what most Windows machines have installed, and it receives security updates until April 2028.
>
> **Pandas** was listed as optional. It is not needed: OpenPyXL and the `csv` module cover the import/export features with a much smaller install.

---

## User roles

| Action | Admin | Compliance Analyst | Viewer |
|---|:---:|:---:|:---:|
| View dashboard, calendar, deadlines, reports | ✅ all | ✅ own scope | ✅ all (read-only) |
| View companies & activities | ✅ all | ✅ assigned only | ✅ all |
| Add / edit / delete companies | ✅ | ❌ | ❌ |
| Create / edit activity types | ✅ | ❌ | ❌ |
| Assign / edit / delete activities | ✅ | ❌ | ❌ |
| Update status, complete, create next occurrence | ✅ | ✅ assigned only | ❌ |
| Add notes, upload documents | ✅ | ✅ assigned only | ❌ |
| Download documents | ✅ | ✅ own scope | ✅ |
| Delete documents | ✅ | ❌ | ❌ |
| Import data, export companies/activities | ✅ | ❌ | ❌ |
| Export reports | ✅ | ✅ | ❌ |
| Audit history, user management, send reminders | ✅ | ❌ | ❌ |

**How it is enforced** (`accounts/permissions.py`):

- `@admin_required`, `@editor_required` and `@login_required_any` decorators protect every view. A blocked user gets HTTP **403** with a friendly page.
- `visible_companies()`, `visible_activities()` and `visible_documents()` scope querysets, so an analyst requesting another analyst's activity gets **404**: it does not exist for them.
- `can_update_activity()` performs the object-level check before any update, note or upload.
- Tests post directly to protected URLs as Analyst and Viewer and confirm nothing changes.

---

## Database structure

```
User (accounts_user, custom AbstractUser + role)
 ├─< Company.assigned_analyst            (SET NULL)
 ├─< ComplianceActivity.assigned_to      (SET NULL)
 └─< AuditLog.actor / ActivityNote.author / Document.uploaded_by

Company ───────────< ComplianceActivity >──────── ActivityType
   │                        │   │   (PROTECT: a used type cannot be deleted)
   │                        │   └─ previous_occurrence (OneToOne → self)  recurring chain
   │                        ├──< ActivityNote
   │                        ├──< Document  (activity optional, SET NULL)
   │                        └──< AuditLog  (SET NULL: history survives deletion)
   ├──< Document
   └──< AuditLog
```

| Table | Key fields | Important rules |
|---|---|---|
| `accounts_user` | username, role, job_title, phone | Role = admin / analyst / viewer |
| `companies_company` | name, **registration_number (unique)**, industry, country, state, contact, status, assigned_analyst | Registration number normalised to upper case |
| `compliance_activitytype` | name (unique), category, default_frequency, custom_frequency_days, default_reminder_days, required_document_types (JSON), is_active | Reusable template |
| `compliance_complianceactivity` | company, activity_type, assigned_to, start/due/completion dates, priority, status, frequency, reminder fields, previous_occurrence | **Unique (company, activity_type, due_date)**; **CHECK due_date ≥ start_date**; indexes on status+due_date |
| `compliance_activitynote` | activity, author, text, created_at | Dated notes |
| `compliance_document` | name, document_type, file, company, activity, expiry_date, uploaded_by | Private storage, protected download |
| `compliance_auditlog` | action, actor, company, activity, object_repr, message, changes (JSON), created_at | Read-only in admin |

---

## Application workflow

```
Admin: add company ─► assign activity (type, analyst, dates, priority, frequency)
                          │
                          ▼
   Dates decide the deadline state automatically:
   on track ─► upcoming (≤7 days) ─► due today ─► overdue
                          │
                          ▼
   Reminder window reached ─► navbar bell + Reminders page + email (console)
                          │
                          ▼
Analyst: upload documents ─► add notes ─► status: In Progress ─► Submitted
                          │                          (Rejected ─► rework)
                          ▼
   Completed / Approved (completion date required, missing-documents warning)
                          │
                          ▼
   Recurring? ─► next occurrence created once (+1/3/6/12 months or custom days)
                          │
                          ▼
   Dashboard, calendar and reports update; every step is in the audit history
```

**Example:** Bluepeak Logistics has a **monthly GST Return Filing** due on the 20th, assigned to Rohan (analyst1). Five days before (its reminder window) it shows in Rohan's reminders and he gets an email. He uploads the filing receipt, adds the note "Return filed on portal", sets Submitted, then Completed with today's date. ComplyTrack creates next month's GST filing automatically, and the report counts it as completed on time.

---

## Windows setup

### Prerequisites

1. **Python 3.12 or 3.13 (64-bit)**: https://www.python.org/downloads/. Tick **"Add python.exe to PATH"**.
2. **MySQL 8 Server**: install with *MySQL Installer for Windows* (https://dev.mysql.com/downloads/installer/), choose **Server only** or **Developer Default**, and remember the **root password**. The Windows service is usually called `MySQL80` or `MySQL84`.

### Quick setup (recommended)

1. Extract `ComplyTrack_Final.zip`, for example to `C:\Projects\ComplyTrack`.
2. Open the folder that contains `START_HERE.txt` and `manage.py`.
3. Double-click **`setup.bat`**. It:
   1. checks the Python version
   2. creates `venv`
   3. installs the packages
   4. asks for the MySQL host, port, username, password (hidden) and database name
   5. saves them to `.env`
   6. creates the database if it does not exist
   7. runs migrations
   8. loads demo data
   9. shows the login credentials
4. Double-click **`start.bat`**. The browser opens at http://127.0.0.1:8000/

Running `setup.bat` again is **safe**. It keeps `.env` (unless you choose to change it), never drops the database, migrations only add changes, and demo data is added only once. To rebuild just the demo records, run **`reset_demo.bat`** (asks you to type `YES`; your own companies and all users are untouched).

### Manual commands (Command Prompt)

```bat
cd C:\Projects\ComplyTrack
python -m venv venv
venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
python scripts\configure.py
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

Next time:

```bat
cd C:\Projects\ComplyTrack
venv\Scripts\activate
python manage.py runserver
```

### Useful commands

| Command | Purpose |
|---|---|
| `python manage.py seed_demo` | Create demo users and data (safe to repeat) |
| `python manage.py seed_demo --reset` | Rebuild only demo records with fresh dates |
| `python manage.py send_reminders` | Email due/overdue reminders (printed in the console) |
| `python manage.py createsuperuser` | Create your own admin account |
| `python manage.py changepassword admin` | Reset a password |
| `python manage.py test` | Run all tests |

Sample files for manual testing are in `sample_data/`:

| File | Use |
|---|---|
| `import_companies_sample.csv` | 3 fictional companies to import |
| `import_activities_sample.csv` | Valid activity import |
| `import_companies_with_errors.csv` | Shows row-level validation errors |
| `import_activities_with_errors.csv` | Shows row-level validation errors |
| `documents/` | Fictional PDF, PNG, CSV and XLSX documents |
| `documents/fake_invoice_not_really_pdf.pdf` | Rejected by the upload validation |

---

## Login credentials

| Role | Username | Password |
|---|---|---|
| Admin | `admin` | `Admin@12345` |
| Compliance Analyst | `analyst1` | `Analyst@12345` |
| Compliance Analyst | `analyst2` | `Analyst@12345` |
| Compliance Analyst | `analyst3` | `Analyst@12345` |
| Viewer (read-only) | `viewer` | `Viewer@12345` |

These are demo credentials for a local portfolio app. Change them before any real use.

---

## Testing

```bat
venv\Scripts\activate
python manage.py test
```

or double-click **`run_tests.bat`**. Django creates a temporary `test_complytrack` database in MySQL and drops it afterwards, so your MySQL user needs permission to create databases (root does). Expected result: `Ran 74 tests ... OK`.

| Area | What is tested |
|---|---|
| Authentication | Login, wrong password, logout, hashed passwords, inactive users, profile, password change |
| Role permissions | 403 for forbidden actions, 404 outside an analyst's scope, admin cannot demote themselves |
| Company CRUD | Create, edit, delete with confirmation, normalised duplicate detection, search/filters |
| Activity CRUD | Create, edit (assignee/due-date/status audit rows), delete, analyst updates, filters |
| Deadline calculations | Overdue / due today / upcoming / on track / completed / expired, month arithmetic |
| Recurring | Monthly, quarterly, half-yearly, yearly, custom; duplicate prevention (3 layers) |
| Validation | Due < start (form + DB constraint), completion date rules |
| CSV import | Success (CSV and XLSX), row-level errors, missing columns, duplicates in file and DB, nothing saved on error |
| Export | Filtered CSV, XLSX content, report workbook, export permissions |
| Documents | All allowed types, fake content, wrong extension, empty and oversized files, company/activity mismatch, download permissions, required-document warning |
| Audit and reminders | Audit page admin-only, note audit with actor, reminders sent once |
| Viewer read-only | Can read every page; every write endpoint returns 403 and data is unchanged |
| **Complete workflow** | Company → assignment → reminder → document → note → status → completion → next occurrence → report |

---

## Screenshots

| | |
|---|---|
| **Login** ![Login](docs/screenshots/01-login.png) | **Dashboard** ![Dashboard](docs/screenshots/02-dashboard.png) |
| **Companies** ![Companies](docs/screenshots/03-companies.png) | **Company detail** ![Company](docs/screenshots/04-company-detail.png) |
| **Activities** ![Activities](docs/screenshots/05-activities.png) | **Activity detail** ![Activity](docs/screenshots/06-activity-detail.png) |
| **Calendar** ![Calendar](docs/screenshots/07-calendar.png) | **Deadlines** ![Deadlines](docs/screenshots/08-deadlines.png) |
| **Documents** ![Documents](docs/screenshots/09-documents.png) | **Reports** ![Reports](docs/screenshots/10-reports.png) |
| **Import** ![Import](docs/screenshots/11-import.png) | **Import validation errors** ![Errors](docs/screenshots/12-import-errors.png) |
| **Audit history** ![Audit](docs/screenshots/13-audit-history.png) | **Reminders** ![Reminders](docs/screenshots/14-reminders.png) |
| **Activity types** ![Types](docs/screenshots/15-activity-types.png) | **Mobile (analyst)** ![Mobile](docs/screenshots/16-mobile-dashboard.png) |
| **Completed recurring activity with audit trail** ![Completed](docs/screenshots/17-completed-recurring.png) | |

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `'python' is not recognized` | Reinstall Python with "Add python.exe to PATH", or use `py` instead of `python`. |
| `mysqlclient` fails to install | Use **64-bit Python 3.12 or 3.13** (they have ready-made wheels). Then run `setup.bat` again. |
| *Access denied - the username or password is wrong* | Re-run `setup.bat` and type the correct MySQL password (the one set in MySQL Installer). |
| *Cannot reach MySQL* | Open **Services** (`Win + R`, then `services.msc`) and start **MySQL80/MySQL84**. Check the port (default 3306). |
| *MySQL 8.4 or later is required* | You are using Django 6. Install the project's requirements: `pip install -r requirements.txt` (Django 5.2 LTS). |
| Tests fail with *permission denied to create database* | Use the `root` user, or `GRANT ALL ON test_complytrack.* TO 'youruser'@'localhost';` |
| Port 8000 already in use | `python manage.py runserver 8001` |
| Forgot admin password | `python manage.py changepassword admin` |
| Want fresh demo dates | Run `reset_demo.bat` |
| Charts do not show | They load Chart.js from a CDN. Check your internet connection. |

---

## Security notes

- Passwords are hashed by Django (PBKDF2 with a salt). They are never stored in plain text.
- Database credentials live in `.env`, which is listed in `.gitignore`. `.env.example` contains placeholders only.
- Every permission is enforced on the server (decorators, queryset scoping, object checks). Templates only hide buttons for convenience.
- CSRF protection on every form. Logout is a POST request.
- Uploaded files are validated (extension, size, magic bytes) and served only through a login-protected view that checks scope. There are no public media URLs.
- Imports run inside a single transaction: either every row is saved or none.
- The audit log cannot be edited from the UI or the Django admin.
- `DEBUG=True` and console email are for local demo use only. Production would need `DEBUG=False`, a strong secret key, HTTPS, real SMTP and `collectstatic`.

## Limitations

- Deadlines and frequencies are user-defined. ComplyTrack does not contain real regulatory rules and is not legal advice.
- Reminder emails use the console backend. Automatic daily sending needs Windows Task Scheduler or cron to run `manage.py send_reminders`.
- No multi-tenant separation between different client organisations.
- Large imports are processed during the request (fine for hundreds of rows, not for very large files).
- Not deployed to production. It runs locally as a portfolio project.

## Future improvements

- Scheduled reminders with Celery/Redis and real SMTP or WhatsApp/SMS notifications
- Approval workflow (maker-checker) before an activity can be marked Approved
- Regulation library mapping company type and industry to suggested activity types
- REST API (Django REST Framework) and single sign-on
- File storage on S3/Azure Blob and virus scanning
- Docker deployment and CI pipeline

---

## Resume bullet points

- Built **ComplyTrack**, a **Django 5.2 + MySQL 8** compliance workflow application for tracking company registrations, filings, licence renewals and reviews across fictional companies, with Admin, Compliance Analyst and Viewer roles.
- Designed a **relational database schema** (companies, activity types, compliance activities, notes, documents, audit log) with unique and check constraints, indexes and protected foreign keys to prevent duplicate or invalid records.
- Implemented **backend-enforced role-based access control** using custom decorators, object-level checks and queryset scoping, verified by automated tests that call protected endpoints directly.
- Automated **deadline tracking**: overdue, due-today and upcoming states are calculated from dates rather than stored, and **recurring activities** (monthly to yearly or custom) generate their next occurrence with three layers of duplicate protection.
- Built **CSV/Excel import and export** with OpenPyXL, featuring row-level validation errors and all-or-nothing database transactions, plus filter-preserving exports and multi-sheet report workbooks.
- Added an **audit history**, **document management** with content-based file validation and protected downloads, in-app and email reminders, and a **Chart.js dashboard, calendar and reports** built with Django templates and Bootstrap 5.
- Wrote **74 automated tests** covering permissions, validation, recurrence, imports, exports and the complete company-to-report workflow, and added one-click Windows setup scripts.

---

## Interview explanation

**Short (30 seconds):**
"ComplyTrack is a Django and MySQL application for tracking compliance work like registrations, filings and licence renewals for many companies. Admins assign activities to analysts, and the system automatically works out what is due today, upcoming or overdue from the dates. Analysts upload documents, add notes and complete the work. Recurring activities create their next occurrence automatically, and every change is recorded in an audit history. It has role-based access enforced in the backend, CSV/Excel import with row-level validation, a Chart.js dashboard, reports and 74 automated tests."

**Detailed points to mention:**
1. **Data model:** Company → ComplianceActivity ← ActivityType, with notes, documents and audit logs. Database constraints stop duplicates and due-before-start dates.
2. **Calculated, not stored:** *overdue* is a query (`due_date < today` and not closed), so it is always correct without a nightly job.
3. **Recurrence:** completing a monthly activity creates the next one. A row lock, a one-to-one link and a unique constraint prevent double creation.
4. **Security:** permissions checked in every view, plus querysets scoped per user, so an analyst cannot even see another analyst's work.
5. **Import:** validate every row first, show row/column errors, then save everything in one transaction.
6. **Testing:** a single test walks the complete workflow end to end.

The Hinglish version is in **[docs/INTERVIEW_GUIDE_HINGLISH.md](docs/INTERVIEW_GUIDE_HINGLISH.md)**.
