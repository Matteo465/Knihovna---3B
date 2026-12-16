# Repository Guidelines

## Project Structure & Module Organization

This repository is a small Python desktop library application built with PySide6 and SQLite. `main.py` contains the user interface and application flow; `db.py` handles local database operations; and `catalog_api.py` connects to Open Library. SQL setup and optional sample records live in `sql/schema.sql` and `sql/seed.sql`. Database tests are under `tests/`. Runtime data is stored in `data/`; downloaded covers and author portraits are saved under `assets/` when present.

## Build, Test, and Development Commands

Use Python 3 and a virtual environment from the repository root:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python main.py
```

Run the test suite with `python -m unittest discover -s tests -v`. The app creates its SQLite database automatically. `sql/seed.sql` is optional demo data and should only be applied intentionally.

## Coding Style & Naming Conventions

Follow the existing Python style: four-space indentation, `snake_case` for functions and variables, and `CapWords` for classes. Keep database access in `db.py` and external catalog requests in `catalog_api.py`; avoid embedding SQL or network logic in UI handlers when an existing module can own it. No formatter or linter is configured, so keep edits consistent with nearby code and use clear, focused names.

## Testing Guidelines

Use the standard-library `unittest` framework. Add database tests in `tests/test_*.py`, and use temporary directories/databases so tests do not alter `data/smart_library.db`. Cover normal operations and failure cases, especially book availability and loan/return behavior. Run the full discovery command before submitting changes.

## Commit & Pull Request Guidelines

No Git history or repository-specific commit convention is available here. Write concise commit subjects that describe the change (for example, `Validate loan due dates`). Pull requests should explain the user-visible or data-level change, note any schema or configuration impact, and include test results. Add screenshots for changes to the PySide6 interface.

## Data & Configuration

Do not commit personal reader data, credentials, or downloaded private material. Treat the local SQLite database as runtime state; use schema and seed files for intentional database changes. Follow `AI_USAGE.md` and applicable school rules when using AI-assisted work, and verify that you understand and have checked any generated code.
