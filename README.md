# Office Project Management System

A full-stack web application for managing office projects, employee assignments, tasks, daily reports, and team collaboration.

The system supports managers, senior employees, and junior employees, with permissions and workflows based on their responsibilities.

## Technology Stack

### Backend
- Python
- FastAPI
- SQLAlchemy
- PostgreSQL
- Alembic
- Pydantic
- Uvicorn

### Frontend
- React
- TypeScript
- Vite

## Main Features

### Authentication and Account Management
- Manager-created employee invitations
- Invitation acceptance and password setup
- Login and logout using session cookies
- Password reset through email
- Hashed passwords and hashed session tokens
- Login and password-reset rate limiting
- Employee activation and deactivation
- Role-based access control

### Projects
- Create and update projects
- Manage project status
- Add and remove project members
- View project progress
- Track project scope changes
- Preserve historical project records

### Tasks and Subtasks
- Create main tasks and assign eligible senior employees
- Manage task priorities and deadlines
- Record task progress
- Create junior subtasks through the senior workflow
- Submit work for review
- Review submissions and request changes
- Reassign work while preserving assignment history

### Daily Reports
- One daily report per employee, covering their work
- Completed work, remaining work, and blockers
- Drafts, submission, revisions, and corrections
- Senior review of junior report entries
- Approved junior contributions to senior reports
- Reporting requirements and exemption tracking
- Historical reports and submission status

### Blockers and Comments
- Record problems affecting tasks or projects
- Assign responsibility for resolving blockers
- Reassign and resolve blockers
- Add comments to tasks and projects
- Restrict comments to authorized users

### Leave, Holidays, and Coverage
- Employee leave requests
- Manager approval workflows
- Office holiday management
- Reporting exemptions for approved leave and holidays
- Temporary task coverage during employee absence
- Preserve work history when responsibilities change

### Notifications and Email
- In-app notification inbox
- Email invitations and password resets
- Daily reporting reminders
- Background email processing
- Email delivery tracking and recovery workflows

### Frontend
- Dashboard with task and project summaries
- Light and dark themes
- Searchable selection controls for existing records
- Project, task, employee, and reporting screens
- Create and edit dialogs
- Filtering and pagination
- Notification inbox

## User Roles

### Admin / Manager
- Manage projects and project membership
- Invite and manage employees
- Create and assign main tasks
- Monitor progress and submitted reports
- Manage reviewer assignments
- Handle leave, holidays, and task coverage
- Coordinate blocker resolution

### Senior Employee
- Work on assigned main tasks
- Create and manage eligible junior subtasks
- Review assigned junior report entries
- Record progress and submit daily reports
- Include approved junior contributions where permitted

### Junior Employee
- Work on assigned subtasks
- Record progress and submit daily reports
- Submit work for senior review
- Report blockers and respond to requested changes

The backend validates permissions, membership, and eligibility for each operation.

## Reporting Rules

- Application timezone: Asia/Karachi.
- Daily reminder time: 4:10 PM.
- Daily reporting deadline: 4:30 PM.
- Each employee submits one daily report, rather than a separate report for every project.
- Saturdays and Sundays are normally non-working days.
- Approved full-day and half-day leave exempt employees from reporting.
- Office holidays also affect reporting requirements.
- Late submissions retain their actual submission time.

A reporting requirement records whether an employee needs to submit a report for a particular day.

Preparing a requirement does not write or submit the employee’s report.

## Project Structure

```text
PROJECT-MANAGMENT-SYSTEM/
├── app/
│   ├── common/
│   ├── integrations/
│   ├── routers/
│   ├── schemas/
│   ├── services/
│   └── dependencies.py
├── frontend/
│   ├── src/
│   ├── public/
│   ├── package.json
│   └── package-lock.json
├── migrations/
├── tests/
├── main.py
├── config.py
├── database.py
├── model.py
├── schemas.py
├── security.py
├── alembic.ini
├── requirements.txt
├── backend_structure_manifest.json
├── verify_backend_structure.py
├── .gitignore
└── README.md
```

## Prerequisites

Install the following before running the application:

- Python compatible with the backend dependencies
- Node.js and npm compatible with the frontend package requirements
- PostgreSQL
- Git

The project has been developed using Python 3.13 and Node.js 24.

pgAdmin is optional and can be used to inspect and manage the PostgreSQL database.

## Backend Setup

Run the following commands from the project root in Windows PowerShell.

### 1. Create a virtual environment

```powershell
py -m venv .venv
```

### 2. Activate the virtual environment

```powershell
.\.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, allow scripts for the current terminal session:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
```

Then run the activation command again.

### 3. Install dependencies

```powershell
python -m pip install -r requirements.txt
```

### 4. Create the database

Create a PostgreSQL database named:

```text
office_pms
```

This can be done through pgAdmin or PostgreSQL command-line tools.

### 5. Configure environment variables

Create a `.env` file beside `config.py`.

Example for local development:

```dotenv
APP_NAME="Office Project Management System"
APP_TIMEZONE=Asia/Karachi

DB_HOST=localhost
DB_PORT=5432
DB_NAME=office_pms
DB_USER=postgres
DB_PASSWORD=replace_with_your_database_password
DB_ECHO=false

SESSION_EXPIRE_HOURS=8
SESSION_COOKIE_NAME=office_pms_session
SESSION_COOKIE_SECURE=false

INVITATION_EXPIRE_HOURS=24
INVITATION_LOCAL_TESTING=false
INVITATION_ACCEPT_URL=http://localhost:5173/accept-invitation

EMAIL_ENABLED=false
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USERNAME=
SMTP_PASSWORD=
SMTP_FROM_EMAIL=
SMTP_FROM_NAME="Office Project Management System"
SMTP_STARTTLS=true
SMTP_TIMEOUT_SECONDS=20
```

This example covers the core settings. Check `config.py` for additional settings used by your checkout, including password-reset configuration.

For an HTTPS deployment, set `SESSION_COOKIE_SECURE=true`.

Email delivery requires valid SMTP configuration. When using Gmail, use an app password rather than your normal account password.

Never commit real credentials or `.env` files to Git.

### 6. Apply database migrations

```powershell
python -m alembic upgrade head
```

### 7. Start the backend

```powershell
python -m uvicorn main:app --reload
```

Backend address:

```text
http://127.0.0.1:8000
```

Interactive API documentation:

```text
http://127.0.0.1:8000/docs
```

The reload option is intended for development.

## Frontend Setup

Open a second terminal and navigate to the project root.

### 1. Enter the frontend folder

```powershell
cd frontend
```

### 2. Install dependencies

If the repository contains an up-to-date `package-lock.json`, run:

```powershell
npm ci
```

Otherwise, run:

```powershell
npm install
```

### 3. Start the frontend

```powershell
npm run dev
```

Open the local address printed by Vite, normally:

```text
http://localhost:5173
```

Keep both the backend and frontend terminals running.

The frontend API configuration or Vite proxy must point to the running backend. Check the frontend service configuration and Vite configuration for the settings used by your checkout.

## Running Tests

Run the regular backend test suite from the project root:

```powershell
python -m unittest discover -s tests -v
```

Some integration tests require PostgreSQL and explicit activation.

Use a separate test database named:

```text
office_pms_test
```

In a dedicated test terminal:

```powershell
$env:DB_NAME = "office_pms_test"

python -m alembic upgrade head

$env:RUN_PMS_INTEGRATION = "1"

python -m unittest discover -s tests -v
```

Database integration tests create and modify test records. Never point them at the working office database.

After testing, close the test terminal or remove its overrides:

```powershell
Remove-Item Env:RUN_PMS_INTEGRATION -ErrorAction SilentlyContinue
Remove-Item Env:DB_NAME -ErrorAction SilentlyContinue
```

## Backend Structure Verification

Run:

```powershell
python verify_backend_structure.py
```

The verifier checks:

- Registered HTTP operations
- Duplicate HTTP method/path registrations
- Required endpoint presence
- OpenAPI coverage
- Schema compatibility exports
- Service module imports
- SQLAlchemy relationship configuration

These checks complement functional tests; they do not replace them.

Check for database schema changes that need migrations:

```powershell
python -m alembic check
```

## Frontend Production Build

From the frontend directory:

```powershell
npm run build
```

Build output is written to:

```text
frontend/dist/
```

To preview the build locally:

```powershell
npm run preview
```

The preview server is for local build verification.

## Background Processing

Running the API server and frontend does not, by itself, verify that scheduled reminders or email workers are running.

Configure the project's background worker and scheduling entry points separately when deploying.

Use the worker commands provided by your checkout; the exact entry points are not documented here.

## Troubleshooting

### Vite is not recognized

Install frontend dependencies, then restart the development server:

```powershell
cd frontend
npm ci
npm run dev
```

### npm cannot find package.json

Run npm commands from the frontend directory:

```powershell
cd frontend
```

### PostgreSQL connection fails

Check:

- PostgreSQL is running.
- The configured database exists.
- The username and password are correct.
- The host and port match your PostgreSQL installation.
- Required migrations have been applied.

### Login does not remain active on local HTTP

Check that `SESSION_COOKIE_SECURE=false` in your local development configuration.

Also check the frontend API/proxy configuration and cookie handling. Restart the backend after changing its environment settings.

### Only one employee appears in the task assignee picker

Check that the other employees:

- Are active
- Have the required seniority
- Are current members of the selected project
- Satisfy the operation's eligibility rules

### Reporting requirements are missing

Open the reporting preparation screen, select employees with missing records, and prepare their reporting requirements.

This establishes whether reports are required or exempt; employees still need to write and submit required reports.




## Author

Muhammad Zaid

Developed as an internal office project and task management application.
