# ComplyTrack

A telecom compliance portal built with Python and Django. It shows which wholesale voice customers meet FCC rules, which calls look risky, and what needs work today.

All companies, people, phone numbers, IP addresses and register numbers are made up. The checks use dummy registers inside the project and do not contact the FCC.

## Features

- **Dashboard:** open work, compliance totals and recent risky calls
- **Customers:** live USA and international lists, customer page, add, edit, CSV import with a preview, remove and restore
- **FCC checks:** FCC 499, RMD, FRN and IPR for one customer or for all, with status history and notifications
- **FUSF forms:** one form per customer and year, with a reason when it is pending
- **Call risk:** SIP Shield, Honeypot (with analytics and audio), Bad ANI, Media IP and STIR/SHAKEN
- **Trouble tickets:** customer complaints, vendor tickets, matching and analytics
- **Reputation:** a risk score that lists the reason for every point
- **Reports:** print-ready pages that the browser saves as PDF, and CSV downloads
- **Roles:** Admin, Analyst and Viewer, checked on the server
- **Activity log:** sign-ins, changes, downloads and reports

## Main rules

| Rule | Value |
|---|---|
| Live USA customer | more than $1 of USA revenue |
| Needs a FUSF form | more than $5 of USA revenue |
| Fully compliant | FCC 499, RMD, FRN and IPR are all valid |
| Not compliant | any of those four is not found |
| Ticket match | same calling and called number, at most 72 hours apart |
| Media IP | counted once, and the newest report decides its risk |

## Start

On Windows, run `setup.bat` once, then `start.bat`. Or:

```
python -m venv venv
venv\Scripts\python.exe -m pip install -r requirements.txt
venv\Scripts\python.exe manage.py migrate
venv\Scripts\python.exe manage.py seed_demo
venv\Scripts\python.exe manage.py runserver 127.0.0.1:8090
```

Open http://127.0.0.1:8090. The demo accounts are on the sign-in page.

The project uses SQLite by default. To use MySQL 8, copy `.env.example` to `.env` and fill in the database settings.

## Tests

```
venv\Scripts\python.exe manage.py test
```

## Code

| Path | What it holds |
|---|---|
| `portal/models.py` | database tables |
| `portal/services.py` | business rules |
| `portal/lists.py` | the shared list page: filters, sorting, pages and CSV |
| `portal/views/` | pages, grouped by topic |
| `portal/templates/`, `portal/static/` | screens, styles and scripts |
| `portal/management/commands/seed_demo.py` | dummy data |
| `portal/tests.py` | tests |
