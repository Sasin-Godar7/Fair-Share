# FairShare — Trip & Roommate Expense Splitter

A clean, simple **Python & Django** website for splitting shared trip, apartment, and event expenses among friends or roommates—with exact-cent split math, automatic debt simplification, Day/Night mode, English & Nepali support, and a dedicated History page.

## Features

- **User Accounts:** Sign up, log in, and log out using Django's built-in authentication.
- **Expense Groups:** Create groups for trips or roommates with custom 3-letter currency codes (`USD`, `EUR`, `PKR`, etc.) and add/remove members by username.
- **Flexible Expense Splitting:**
  - **Equal splits:** Pick which members share a bill; remainder cents are distributed automatically.
  - **Exact amounts:** Assign custom dollar/currency amounts per member.
  - **Percentage splits:** Split by percentage (must add up to 100%).
- **Live Balances & Debt Simplification:** Automatically computes who paid what, who owes what, and the fewest transfers needed to settle all debts.
- **1-Click Settle Up:** Click **Mark Settled** on a suggested transfer (or log a custom payment) to clear balances.

## Tech Stack

- **Python 3.12** & **Django** (Templates, Forms, Auth, ORM)
- **HTML & CSS** (zero build step, no Node.js required)
- **SQLite** (zero-config local database)

## Quick Start

```bash
# 1. Enter the project directory
cd expenses_splitter

# 2. Create and activate a virtual environment
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

# 3. Install Django
pip install -r requirements.txt

# 4. Run database migrations
python manage.py migrate

# 5. Start the website
python manage.py runserver
```

Then open **http://127.0.0.1:8000/** in your browser.

## Pages

| URL | Description |
| :--- | :--- |
| `/` | Landing page (logged out) or Groups Dashboard (logged in) |
| `/history/` | Global expense and repayment history across all groups |
| `/signup/`, `/login/`, `/logout/` | User registration and login |
| `/groups/new/` | Create a new shared expense group |
| `/groups/<id>/` | Group overview, balances, suggested settlements, and members |
| `/groups/<id>/history/` | Full expense and repayment history for a group |
| `/groups/<id>/expenses/new/` | Add a new expense (equal, exact, or percentage split) |
| `/admin/` | Django admin panel |

## Running Tests

```bash
python manage.py test -v 2
```

## Project Structure

```text
expenses_splitter/
├── .github/workflows/ci.yml   # GitHub Actions CI (system check + tests)
├── config/                    # Django project settings & root URLs
├── splitter/
│   ├── static/splitter/       # CSS stylesheet
│   ├── templates/splitter/    # HTML templates
│   ├── forms.py               # Django forms
│   ├── web_views.py           # Website views
│   ├── web_urls.py            # Website URL routes
│   ├── models.py              # Database models
│   ├── services.py            # Split math & debt simplification
│   └── tests.py               # Automated tests
├── .env.example
├── .gitignore
├── manage.py
└── requirements.txt
```
