# Ledger

A lightweight, locally hosted personal finance tracker built with Python, SQLite, and vanilla HTML/CSS/JavaScript.

Ledger helps you track everyday spending, import credit-card statements, categorize transactions, monitor cash flow, and manage recurring expenses and savings contributions. It is designed to run locally on your own computer, with data stored in a local SQLite database.

## Features

### Transaction tracking
- Import credit-card and bank transactions from CSV statements.
- Add income and expenses manually, including cash transactions.
- Edit, split, and delete transactions.
- Browse transaction history with filtering and date-based views.
- Automatically skip duplicate statement transactions.

### Automatic categorization
- Categorize transactions using editable built-in merchant rules.
- Optionally use a locally installed Ollama model for AI-assisted categorization.
- Learn from manual category corrections and reuse those preferences on future imports.
- Normalize merchant descriptions to recognize variations in bank transaction descriptions.
- Keep learned merchant preferences separate for each user.

### Categories
- Create, rename, and delete custom categories.
- Assign individual colors to categories.
- Keep transaction, recurring-entry, and learned-category references consistent when categories are renamed or deleted.

### Recurring transactions
- Schedule automatic monthly income or expense entries.
- Track upcoming and previously generated recurring entries.
- Edit or delete recurring rules and review their generated history.

### Financial overview
- Review monthly and yearly income, expenses, and net cash flow.
- Track spending trends and category breakdowns.
- Set a monthly expense target.
- Track TFSA and RRSP contributions, including contribution history by date and institution.

### Local data and user accounts
- Create an account and maintain user-specific transaction history.
- Store application data in a local SQLite database.
- Keep merchant-category learning scoped to each user.
- No external database server or paid AI API is required.

## Getting started

### Requirements

- Python 3.10 or newer.
- Git.
- Windows, macOS, or Linux.

Ollama is optional. It is only needed if you want local AI-assisted transaction categorization.

### 1. Clone the repository

```bash
git clone https://github.com/leeken3/finance-data-pipeline.git
cd finance-data-pipeline
```

If you forked the repository, use your fork's clone URL instead.

### 2. Create a virtual environment

**Windows PowerShell:**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, you can skip activation and use the virtual environment's Python executable directly.

**macOS / Linux:**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

There are currently no third-party runtime dependencies. Ledger uses Python's standard library, including its built-in SQLite and HTTP modules.

No `pip install` step is required to run the application.

To run the automated test suite, install pytest:

```bash
python -m pip install pytest
```

### 4. Start Ledger

**Windows PowerShell:**

```powershell
python app.py
```

Or, without activating the virtual environment:

```powershell
.\.venv\Scripts\python.exe app.py
```

**macOS / Linux:**

```bash
python app.py
```

Open the application in your browser:

[http://127.0.0.1:8000](http://127.0.0.1:8000)

Create an account to get started.

The database is initialized automatically when the application starts. Your local data is stored at:

```text
data/expense_tracker.db
```

Stop the application with `Ctrl + C` in the terminal.

## Optional: Local AI categorization with Ollama

Ledger can use [Ollama](https://ollama.com/) to categorize transactions that aren't recognized by existing merchant rules.

The default configuration uses the lightweight `llama3.2:1b` model.

### 1. Install Ollama

Download and install Ollama from:

https://ollama.com/download

### 2. Download the model

```bash
ollama pull llama3.2:1b
```

### 3. Start Ollama

```bash
ollama serve
```

Depending on your operating system and installation, Ollama may already be running in the background.

### 4. Import transactions

Start Ledger and import a CSV statement. Unknown merchants can be sent to your local Ollama model for categorization.

**Privacy:** The Ollama integration sends merchant descriptions to the local Ollama service. It does not require a third-party AI API key. If Ollama is unavailable, Ledger falls back to its built-in merchant rules and continues processing the import.

### Ollama configuration

The following environment variables can override the default Ollama settings:

| Variable | Default |
|---|---|
| `LEDGER_OLLAMA_URL` | `http://127.0.0.1:11434/api/generate` |
| `LEDGER_OLLAMA_MODEL` | `llama3.2:1b` |

## CSV import format

Ledger accepts CSV statements using common transaction fields and aliases.

A basic example:

```csv
date,description,amount
2026-11-01,STARBUCKS CANADA,-6.75
2026-11-02,SAVE-ON-FOODS,-84.32
2026-11-03,PAYROLL DEPOSIT,2500.00
```

The importer supports:
- Comma, semicolon, and tab-separated files.
- Common date formats, including `YYYY-MM-DD`, `MM/DD/YYYY`, and `21-Nov-26`.
- Common amount formats, including currency symbols, thousands separators, parentheses for negative amounts, and trailing minus signs.
- Duplicate transaction detection.

The importer recognizes common alternatives to `date`, `description`, and `amount`. If a particular bank's export format does not import correctly, its column names and formatting may need to be mapped.

## Running tests

From the project root, with the virtual environment activated:

```bash
python -m pytest
```

## Project structure

```text
finance-data-pipeline/
│
├── app.py                  # Application entry point and request routing
├── database.py             # SQLite connection and schema initialization
│
├── config/
│   ├── settings.py         # Application and environment settings
│   └── merchant_rules.py   # Editable built-in merchant categorization rules
│
├── routes/                 # HTTP request handlers
│   ├── auth.py
│   ├── categories.py
│   ├── dashboard.py
│   ├── imports.py
│   ├── transactions.py
│   └── ...
│
├── services/               # Application and business logic
│   ├── auth.py
│   ├── categories.py
│   ├── dashboard.py
│   ├── transactions.py
│   └── ...
│
├── templates/              # HTML templates and reusable fragments
├── static/
│   ├── css/                # Stylesheets
│   └── js/                 # Browser-side interactions
│
├── utils/                  # Shared formatting and date utilities
├── tests/                  # Automated tests
│
├── data/                   # Local SQLite database (created automatically)
├── .gitignore
├── requirements.txt
└── README.md
```

## Data and security notes

- Ledger is currently intended for local, personal use.
- The application binds to `127.0.0.1:8000`, so it is not configured as a public-facing production service.
- Your SQLite database is stored locally and should be backed up if you want to preserve your financial history.
- Do not commit `.env` files, database files, passwords, API keys, or other personal financial information to GitHub.
- If you fork this repository, your local database and imported transactions are separate from the original repository.

## License

See the repository's license file for usage and redistribution terms.