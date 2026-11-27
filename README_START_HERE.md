# Orbit — Round 2 update

This is a complete source package containing frontend AND backend changes. Read `ROUND_2_AUDIT_AND_VERIFICATION.md` for the audit, recipient rules, tests and remaining requirements. `CHANGED_FILES_ROUND_2.md` lists exact changes from Round 1.

## Apply to your Windows project

1. Keep a copy of your current project and database. Extract this package into a new folder, or merge the complete source into your existing project. Keep your existing backend `.env`; it is not included in this download. Do not copy old node_modules or virtual environments over the source.
2. Open the extracted `PROJECT-MANAGMENT-SYSTEM` folder in VS Code. Confirm `app/routers/employee_directory.py` exists (included from Round 1).
3. In the VS Code PowerShell terminal at the project root:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

The migration is required BEFORE starting the updated backend: it adds blocker and actor references to notifications. It does not delete existing records. Your `.env` must point to your intended PostgreSQL database. If a command fails, stop and inspect that error before continuing.

4. In a second PowerShell terminal:

```powershell
cd frontend
npm ci
npm run dev
```

Open the local URL Vite prints. Keep both terminals running. Normal mode uses your real backend; do not enable `VITE_PREVIEW_MODE=true` for actual work.

## Test commands

Frontend: `npm test`, `npm run build`, `npm run test:browser` (install the Playwright Chromium browser first with `npx playwright install chromium`).

Backend unit suite: `.\.venv\Scripts\python.exe -m unittest discover -s tests`. PostgreSQL integration tests require a separate database named `office_pms_test`, matching test environment variables and `RUN_PMS_INTEGRATION=1`; never point test execution at production.

## What to check first

- Project progress now separates completed tasks from average partial progress.
- Open a project task: its URL remains under the project. Use Discussion, Blockers or History tabs.
- Create a new blocker with a different responsible senior. That person and the project's creator receive in-app updates, excluding the actor.
- Resolve as the responsible senior. Reporter, task assignee and project creator receive updates, excluding the actor and duplicate recipients.
- Open Inbox or the bell; new updates are checked every 30 seconds.

Old blockers do not receive backfilled event notifications, but open responsibilities remain visible. Resolution notes are still required. Undo after saving a resolution and historical scope before/after percentages are not implemented; see the handover for their backend needs.
