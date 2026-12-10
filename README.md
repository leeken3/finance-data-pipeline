# Ledger

Ledger is a locally hosted personal-finance application built with Python, SQLite, and server-rendered HTML/CSS/JavaScript. It tracks transactions, imports CSV statements, categorizes spending, manages recurring entries, monitors TFSA/RRSP contributions, and creates PDF reports.

Ledger is designed for a trusted local computer. It is not currently configured as a public multi-user web service.

## Features

- User accounts with hashed passwords and server-side sessions.
- Login, manual password reset, and email verification-code password recovery.
- Transaction entry, editing, splitting, filtering, and deletion.
- CSV imports with common date/amount formats and duplicate protection.
- Atomic imports: a failed statement import does not leave partial financial data.
- Import history showing rows seen, added, skipped, and failed imports.
- Built-in and learned merchant categorization.
- User-created categories with colors and safe rename/delete handling.
- Recurring monthly income or expense entries with duplicate-safe generation.
- Monthly statements and yearly overview dashboards.
- Reports with selectable reporting periods, PDF preview, charts, savings rate, category breakdown, recurring expenses, and TFSA/RRSP information.
- Integer-cent monetary storage to avoid floating-point accumulation errors.
- Local SQLite database backup download and restore with integrity validation.
- Automatic safety backups before destructive operations and before restore.
- Ledger favicon and branded PDF report header.
- Optional local Ollama categorization; no paid AI API is required.

## Requirements

- Python 3.10 or newer.
- Git.
- Windows, macOS, or Linux.
- A modern browser.

Ledger has no required third-party runtime packages. SQLite, HTTP serving, SMTP support, and PDF generation use Python's standard library. `pytest` is needed only for tests.

## Fork and run Ledger locally

### 1. Fork and clone

Fork the repository on GitHub, then clone your fork:

```bash
git clone https://github.com/YOUR_USERNAME/finance-data-pipeline.git
cd finance-data-pipeline
```

If you are cloning the original repository directly, replace the URL with its repository URL.

### 2. Create a virtual environment

Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell prevents activation, use the virtual-environment executable directly:

```powershell
.\.venv\Scripts\python.exe app.py
```

macOS/Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install test tooling

No package installation is required to run Ledger. To run the test suite, install pytest:

```bash
python -m pip install pytest
```

### 4. Configure optional environment variables

Copy `.env.example` to `.env` if you want to configure SMTP password recovery or Ollama:

Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

macOS/Linux:

```bash
cp .env.example .env
```

Never commit `.env`. It may contain SMTP credentials or other secrets.

### 5. Start the application

All platforms:

```bash
python app.py
```

On Windows, the included launcher can also start Ledger and open the browser:

```powershell
expenses run
```

The launcher is `expenses.cmd`. Run it from the project directory, or add the project directory to your Windows `PATH` if you want `expenses run` to work from another directory.

Open:

```text
http://127.0.0.1:8000
```

The database schema is created automatically on startup. Stop Ledger with `Ctrl+C`.

## Local data locations

The application database is created at:

```text
data/expense_tracker.db
```

Automatic safety backups are stored under:

```text
data/backups/
```

These files are intentionally ignored by Git. Do not commit personal financial data or database backups to a public repository.

## Environment variables

The application reads `.env` from the project root. All settings are optional unless you want the related feature.

### Ollama

| Variable | Default |
|---|---|
| `LEDGER_OLLAMA_URL` | `http://127.0.0.1:11434/api/generate` |
| `LEDGER_OLLAMA_MODEL` | `llama3.2:1b` |

### Password recovery SMTP

| Variable | Example |
|---|---|
| `LEDGER_SMTP_HOST` | `smtp.gmail.com` |
| `LEDGER_SMTP_PORT` | `587` |
| `LEDGER_SMTP_USERNAME` | `your-account@gmail.com` |
| `LEDGER_SMTP_PASSWORD` | SMTP password or provider app password |
| `LEDGER_SMTP_FROM` | `your-account@gmail.com` |
| `LEDGER_RESET_PEPPER` | long random private secret |

For Gmail, enable two-step verification and create a Gmail App Password. Use the App Password in `LEDGER_SMTP_PASSWORD`; do not use your regular Gmail password. The recipient can use any email provider.

Password recovery works as follows:

1. The user enters an email address.
2. If an account exists, Ledger sends a six-digit code.
3. The code expires after 10 minutes and is limited to five attempts.
4. Reset requests are limited to three per account per hour.
5. After verification, the user chooses a new password.

The application returns generic responses for unknown accounts and does not display raw SMTP errors.

## CSV imports

Ledger accepts comma-, semicolon-, and tab-separated CSV files with common aliases for date, description, amount, debit, credit, and transaction type columns.

Example:

```csv
date,description,amount
2026-11-01,STARBUCKS CANADA,-6.75
2026-11-02,SAVE-ON-FOODS,-84.32
2026-11-03,PAYROLL DEPOSIT,2500.00
```

Supported behavior includes:

- ISO, North American, and common bank date formats.
- Currency symbols, thousands separators, parentheses, and trailing minus signs.
- Negative purchases in amount-only CSV files.
- Explicit credit, payment, and refund classification.
- Duplicate statement protection.
- Import history and row-level counts.

Review the import result and import history after uploading a statement. Keep original statements separately if you need to audit a bank account later.

## Reports and PDF export

Open the **Reports** tab from the dashboard to:

- Select this month, last month, year to date, last year, or a custom period.
- Include or exclude summary, monthly cash flow, category breakdown, recurring expenses, and TFSA/RRSP sections.
- Preview the selected sections before generating the PDF.
- Download a branded PDF containing charts and period totals.

Monthly cash-flow charts use income and expenses by month. Contribution charts use actual deposit dates for monthly activity. RRSP tax-year attribution is displayed separately because an RRSP deposit date and tax year can differ.

## Backup and restore

The **Backup** page provides:

- A downloadable SQLite database backup.
- Restore from a previously downloaded backup.
- Automatic safety backup before restore and destructive actions.
- SQLite integrity validation before replacement.

Backups are full local-database backups. They include every profile, session, transaction, contribution, category, and setting on that Ledger installation. Restore replaces the entire live database, so use this feature only on a trusted local computer and keep an additional copy of important backups.

The backup endpoints accept local loopback requests by default and are not intended for public hosting.

## Optional Ollama categorization

1. Install [Ollama](https://ollama.com/download).
2. Download the default model:

```bash
ollama pull llama3.2:1b
```

3. Start Ollama if it is not already running:

```bash
ollama serve
```

Ledger sends merchant descriptions only to the local Ollama service. If Ollama is unavailable, built-in rules and learned categories continue to work.

## Run tests

From the project root:

```bash
python -m pytest -q
```

The test suite covers authentication, account isolation, transaction edits/deletes, recurring-entry idempotency, CSV classification, report calculations, refunds, backups, foreign-key enforcement, password recovery, and PDF/favicon handling.

## Project structure

```text
finance-data-pipeline/
├── app.py                  Application entry point and request routing
├── database.py             SQLite schema, migrations, and connections
├── config/
│   ├── settings.py         Environment-backed configuration
│   └── merchant_rules.py   Built-in categorization rules
├── routes/                 HTTP route handlers
│   ├── auth.py             Login and password recovery
│   ├── backups.py          Backup and restore
│   ├── imports.py          CSV imports
│   ├── reports.py          Reports, previews, and PDF generation
│   └── transactions.py     Transactions, recurring entries, and contributions
├── services/               Business logic
│   ├── auth.py
│   ├── backups.py
│   ├── email.py
│   ├── finance.py          Central financial calculations
│   ├── reports.py
│   └── transactions.py
├── templates/              Server-rendered HTML templates
├── static/
│   ├── css/                Stylesheets
│   ├── js/                 Browser interactions
│   └── favicon.png         Shared Ledger browser/header/PDF artwork
├── tests/                  Automated tests
├── data/                   Local database and ignored backups
├── .env.example            Safe configuration template
├── expenses.cmd            Windows launcher
└── README.md
```

## Security and deployment notes

- Ledger is intended for local personal use.
- The default server binds to `127.0.0.1:8000`.
- Passwords are hashed and never stored in plaintext.
- Sessions are stored server-side and invalidated on logout or password changes.
- Financial calculations use integer cents.
- Do not expose the application publicly without adding production authentication, HTTPS, CSRF protection, secure cookie settings, rate limiting, and a proper per-user backup/export model.
- Never commit `.env`, database files, backups, SMTP passwords, reset peppers, or personal CSV statements.

## License

See the repository license file for usage and redistribution terms.
