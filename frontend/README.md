# Current UX update

Read ../README_START_HERE.md for installation and ../UX_AUDIT_AND_VERIFICATION.md for current behavior, tests and remaining backend needs. The notes below describe the original frontend scaffold; the root update guide takes precedence.

# Orbit · Office PMS frontend

A replacement React + TypeScript frontend for your existing FastAPI application. No backend files, database records, migrations, permissions, or endpoint definitions are changed by this package.

## Install on your Windows computer

1. Stop the current Vite frontend terminal with Ctrl+C.
2. Rename your current `frontend` folder to `frontend-backup`.
3. Extract this ZIP. Place its `frontend` folder beside your existing `main.py`.
4. Open two terminals in your project directory.

Backend terminal:

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --reload --host 127.0.0.1 --port 8000
```

Frontend terminal:

```powershell
cd frontend
npm ci
npm run build
npm run dev
```

Open **http://localhost:5173** and sign in with your existing manager or employee account. Vite forwards `/api/*` to `http://127.0.0.1:8000/*`. Change only `vite.config.ts` if your backend listens elsewhere. The frontend never needs database credentials.

Use your existing local HTTP cookie configuration. If signing in succeeds but the session is not retained, inspect the backend's `session_cookie_secure` setting: secure cookies require HTTPS. Do not change production cookie security to accommodate local development. Use `localhost` consistently in the browser.

The API layer sends `credentials: include` and the existing `X-Requested-With: office-pms` header for writes. It does not store passwords or session tokens in localStorage.

## Preview without database changes

```powershell
cd frontend
$env:VITE_PREVIEW_MODE="true"
npm run dev
```

An explicit **DESIGN PREVIEW** banner appears. Settings lets you switch between sample manager, senior, and junior accounts. Sample create/edit actions explain that they are not saved. Only sample notification read state changes in memory. No preview action reaches your API.

Stop Vite and return to live mode:

```powershell
Remove-Item Env:VITE_PREVIEW_MODE -ErrorAction SilentlyContinue
npm run dev
```

If you set `VITE_PREVIEW_MODE=true` in a local environment file, also remove that setting or change it to false before restarting. Build-time preview mode must be disabled before a live deployment.

## What changed and why

| Previous problem | New interaction | HCI principle |
| --- | --- | --- |
| Remembering numeric references | Searchable project, task, employee and record pickers with names and context | Recognition rather than recall |
| Choosing an endpoint from a long menu | Dedicated Projects, Tasks, Team, Reports, Calendar and Inbox screens; advanced actions remain available in contextual drawers | Match with users' work; progressive disclosure |
| Generating a reporting day blindly | Coverage check shows existing and missing requirements before enabling preparation | Visibility of system status; error prevention |
| Leaving the current page to create related data | Nested project/specialty creation drawers and project-member multi-select | Efficiency and continuity |
| Unclear form failures | Required markers, validation, disabled invalid submit, server feedback, no automatic write retries | Error prevention and recovery |
| Lost work when closing | Escape/close confirmation for dirty drawers, before-unload warning | User control |
| Hard-to-scan records | Sortable tables, search, named filters, column visibility, pagination, saved table views and CSV export | Flexibility and efficiency |
| Inconsistent styles | Shared CSS tokens, light/dark themes, reusable controls, Inter and Lucide | Consistency |
| Mouse-only navigation | Command search, keyboard pickers, focus rings, modal focus management, skip link | Accessibility |

## Screens

- **Dashboard:** live project/task totals, completion donut, today's tasks, calendar, current progress by project, timeline, and notification activity.
- **Tasks:** named filters, task statistics, sortable table, task detail drawer, progress/submission/review workflows, editing and manager bulk archive.
- **Projects:** cards, board and list views; project detail, progress, team memberships, comments and blockers.
- **Team:** employee directory for managers, specialties, invitations, account activation/deactivation actions.
- **Reports:** manager setup completeness, submission status, team reports, reviewer assignment; employee drafts and submissions; senior review inbox and contributions.
- **Calendar:** task deadlines, holidays, leave requests and existing coverage actions.
- **Inbox:** notifications with optimistic read state and a short Undo window.
- **Settings:** theme, account details, help, and manager email-job investigation tools.
- **Authentication:** existing sign-in, invitation acceptance and password-reset APIs.

## Reporting workflow in plain language

1. **Manager — Reports → Today's setup:** check who has a reporting requirement. Select missing employees by name and prepare their day. The backend calculates leave/holiday exemptions.
2. **Employee — Reports → My daily report:** choose the day, create/open a draft, and add general, project, or task work updates. Existing records are selected by name.
3. **Manager — Assign reviewers:** give junior general entries an eligible senior. Task entries keep the backend's task-reviewer rules.
4. **Employee:** submit the populated draft. The backend validates ownership, reviewer eligibility, historical dates, and lateness.
5. **Senior — Review inbox:** read the submitted entry, approve it or request changes. Approved junior entries can be included in a senior report under existing backend rules.
6. **Manager:** read team reports and submission status. Preparing requirements is different from writing or submitting reports.

## API contract and remaining limitations

The 89 feature actions in `src/services/routes.json` are matched against the uploaded backend's 98-operation OpenAPI document. Live mode loads `/openapi.json`; the bundled contract is for preview/testing. No new endpoint is called or invented.

Some requested features cannot be fully supported by the current contract:

| Capability | Current behavior | Backend capability needed for a fuller UI |
| --- | --- | --- |
| Named employee assignment for senior users | Managers get `/users`; live employee roles see only their own profile and unavailable directory pickers explain the restriction. Preview has sample names. | An authorized minimal employee directory or eligible-assignee lookup returning names, IDs, seniority and specialty. No proposed URL is called. |
| Meetings | Clearly labeled sample meetings in preview; unavailable state in live mode | Meeting list/create/edit endpoints |
| Tags | Not fabricated or sent in task requests | Tag definitions and task-tag relationships |
| Multiple assignees on one task | The task form selects one owner; project membership supports multi-select | A different task contract; deliberately not changed here |
| Arbitrary task status editing | Status opens the actual progress/submission/review workflow | Not a missing UI feature: current backend intentionally controls transitions |
| Undo after destructive server changes | No pretend undo for archive or deactivation. Notification Undo cancels its delayed write before it is sent. Leaving Inbox during that delay cancels pending read writes. | Reversal endpoints would be needed for genuine server-side undo |
| Current report reviewer and historical contribution labels | Named selection is used where metadata exists; old contributions outside the latest feed may have a generic historical label | Reviewer/entry metadata on those read responses |
| Historical KPI changes, Gantt dependencies, meeting scheduling | Current totals/progress and elapsed project timeline are shown; historical percentages/dependencies are not invented | Historical metrics and dependency/scheduling data |
| Profile/email editing and workspace switching | Existing account information and one office workspace | Corresponding backend endpoints |

Native date/date-time inputs are used as date pickers. Date ranges use paired date controls. Existing record names are chosen; titles, descriptions, invitations' new names/emails, and explanations still require typing because they are new content.

Advanced workflows use the same shared validated drawers. Some eligibility checks can only be enforced by the backend, whose response is displayed. Permission-sensitive task or report changes remain subject to server validation even after client selection.

Tables page locally after reading all authorized pages. Workspace loading limits concurrent per-project calls to four. This is appropriate for your small office; a much larger installation would benefit from authorized server search/aggregate endpoints. Saved views persist search/sort/column preferences on the current browser, not shared server-side views.

The current backend does not expose all historical names and eligibility metadata. This frontend therefore cannot promise that every historical or employee-only workflow is completely selectable without a future read-only API addition. It never substitutes a numeric text field to hide that limitation.

## Project structure

- `src/App.tsx` — authentication gate, workspace state, routes, drawer stack.
- `src/main.tsx` — React and query providers.
- `src/styles.css` — shared tokens, light/dark styles and responsive layout.
- `src/services/` — API transport, contract catalog, named-choice loading, types and isolated preview data.
- `src/lib/` — shared context, dates, formatting and browser preferences.
- `src/components/` — app shell, forms/drawers, combobox and multi-select, table, status/priority/avatar components, charts, calendar, toasts and state displays.
- `src/pages/` — Dashboard, Tasks, Projects, Team, Reports, CalendarPage, Inbox, Settings and Auth.
- `tests/` — component, transport and contract tests; browser smoke suite.
- `SOURCE_CODE.md` — complete readable source listings for screens, components and configuration (generated JSON/lockfiles remain in their normal files).

Stack: React + TypeScript + Vite, TanStack Query/Table, React Hook Form, Zod, Recharts, Radix Dialog/Popover, cmdk and Lucide. Styling uses CSS variables rather than introducing Tailwind/shadcn; this keeps tokens directly editable in one stylesheet.

## Checks

```powershell
npm test
npm run build
```

Optional real-browser smoke checks (sample data only):

```powershell
npx playwright install chromium
npm run test:browser
```

See `VALIDATION.md` for checks performed in the delivery environment. No test in this package writes to your PostgreSQL database. Browser tests start their own preview server on port 5175.

Before using real workflows, run a local smoke test with your manager, senior and junior accounts: login, pick a project, open a task, save a draft, submit/review a report, and refresh to verify persistence. These live checks were not performed against your Windows machine.

For production, serve `dist` with SPA fallback to `index.html` and reverse-proxy `/api/` to your FastAPI service while stripping `/api`. Vite's development proxy is not included in static production hosting. Keep HTTPS and your existing session security settings enabled in production.
