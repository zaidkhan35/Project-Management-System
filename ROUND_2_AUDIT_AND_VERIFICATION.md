# Orbit — Round 2 engineering handover

This package contains actual frontend and backend changes, based on the previously delivered Office_PMS_UX_Update source. It has not been installed on your Windows computer or production database. Do not interpret preview fixtures as your saved project records.

## 1. Audit

Stack: React 19, TypeScript, Vite, plain CSS, Radix dialogs, TanStack Query/Table; FastAPI, SQLAlchemy, PostgreSQL, Alembic. The frontend API layer uses `/api`; Vite proxies to the configured backend. Existing business permissions and request bodies remain in place.

| Problem | Files/endpoints inspected | Root cause / evidence | Heuristics |
|---|---|---|---|
| Progress | `pages/Projects.tsx`, `CompletionCard.tsx`, `app/services/core/project_progress.py`, GET `/projects/{id}/progress` | Page calculated an average from the workspace snapshot; modal separately fetched a backend average. Both were ambiguously named. The actual backend `progress_percent` is the mean of latest main-task progress, NOT completed-count / task-count. Different snapshots, scope or records can disagree. The screenshots cannot prove which caused 26 vs 20. | 1, 2, 4, 10 |
| Duplicate Deployment | `services/api.ts`, `pages/Projects.tsx`, `app/services/core/tasks.py` | Task query returns records by task ID, without a duplicating join; names are not unique. We cannot tell from screenshots whether the two records share an ID. Workspace now deduplicates identical IDs only; different records with the same title are preserved. No database record was deleted. | 2, 5, 6 |
| History | `TaskDetails.tsx`, `RecordDetails.tsx`, GET task progress/assignments/submissions | Generic API record renderer exposed technical labels and split the story across three views. | 1, 2, 6, 8 |
| Tabs | `TaskDetails.tsx`, `Reports.tsx`, `styles.css`, `ui.tsx` | Ad hoc buttons, cramped spacing, weak active state and no tab keyboard semantics. | 4, 6, 7, 8 |
| Blocker notifications | `app/services/core/blockers.py`, notification model/services/router | Blocker transactions created audit events but no notifications. Existing notifications table already supported recipient isolation and unique deduplication keys. | 1, 3, 5, 9 |
| Navigation | `App.tsx`, `Projects.tsx`, `Tasks.tsx`, `AppShell.tsx` | Project task links sent users to global Tasks and discarded project context. | 1, 3, 4, 6 |
| Inbox | `Inbox.tsx`, `AppShell.tsx`, `/notifications` | Basic listing/read-one existed; no bulk-read endpoint, notification panel, polling arrival feedback or blocker-specific links. | 1, 3, 6, 9 |

## 2. Plan and recipient rules

Progress uses one API-backed component and shared aggregate calculation. Timeline combines task progress, assignment and submission/review events. Accessible tabs share one component. Project routes retain their background page. Inbox and bell share one notification center. Backend notification writes occur before the existing blocker transaction commits.

| Event | Responsible | Reporter | Task assignee | Project manager |
|---|---|---|---|---|
| Created | Yes | No, unless another recipient role applies | No, unless another recipient role applies | Yes |
| Resolved | No, unless another recipient role applies | Yes | Yes | Yes |

Exclude the actor; collapse overlapping roles into one recipient; skip inactive recipients. The current project model has `created_by`, not a separate manager field. This implementation treats the project's creator as its manager. A separately assigned project manager requires an additional business/data-model decision.

Routes:

- `/projects` — project list.
- `/projects/:projectId?section=tasks|discussion|blockers|history` — project context.
- `/projects/:projectId/tasks/:taskId?tab=overview|subtasks|discussion|blockers|history` — drawer over the project.
- Add `&blocker=:blockerId` for the exact blocker, highlighted and scrolled into view.
- `/tasks?task=:taskId&tab=...` — existing global task links retained; filters use query parameters.
- `/reports?tab=...` — permitted report view persists in URL.
- `/inbox` — full notification center.

## 3. Implementation

Reusable components: `TabBar`, `ProgressCard`, `HistoryTimeline`, `NotificationBell`, `NotificationCenter`, `BlockingOthers`, `ResolveBlocker`, `Breadcrumb`. API calls and shared calculation/link helpers live in `services/progress.ts` and `services/notifications.ts`.

Progress explicitly separates completion (Done main tasks / total) from average task progress. Counts are mutually exclusive: Done, otherwise Blocked when an open blocker exists, otherwise In progress (includes review), otherwise To do. Subtasks and archived tasks are excluded. Dashboard aggregate averages are weighted by main-task counts. The project list, detail and history tab reuse the same component.

History groups events by date, sorts newest first, uses actor names, relative times with exact timestamps, progress deltas and reason notes. Filters and Load more replace raw field lists. Task submissions are not daily reports: no report URL is invented where the API has no report relationship.

Tabs use ARIA roles, active underline, count badges, arrow/Home/End navigation, horizontal scrolling and selected-tab scrolling. Drawers are up to 720px wide and full width on mobile, with a fixed header. Projects, task drawers and reports use the same component. Open/resolved blockers are separated; the selected resolved blocker is expanded automatically.

Notifications poll every 30 seconds, highlight unread messages, group Today/Earlier, support read-one/read-all, paginate and link to blocker context. Bell shows an unread count. Dashboard, own task rows and task drawers expose responsible-blocker signals. Signals are user-level responsibilities; the model does not identify which of the responsible person's own tasks caused the blocker, so that dependency is not invented.

### Backend additions included

- Migration `20261127_blocker_notifications` adds nullable `actor_id` and `blocker_id` to the existing notifications table. It preserves the original at-most-one-target constraint. Task notifications use task_id; project blockers use project_id. No duplicate notifications table.
- `app/services/blocker_notifications.py`: recipient calculation, message construction, same-transaction event insertion; existing unique deduplication_key used.
- Existing create task blocker, create project blocker and resolve services emit events; no external email or push is sent.
- PATCH `/notifications/read-all`: session-owned unread rows only, existing write header required.
- GET `/blockers/responsible-for-me`: current user's open responsibilities, current project access, pagination.
- GET `/projects/{id}/scope-history`: paginated historical scope events with current project membership/manager access.
- Project progress response adds `status_counts` and `blocked_task_ids`; all pre-existing fields keep their meanings.

### Backend needs / deliberately unfinished requirements

1. **Historical scope before/after totals:** old events do not store counts or percentages. UI shows real scope events and explains this limitation. Historical before/after comparisons: **UI done, backend pending** snapshot-field design and historical-data availability. No fake historical percentages.
2. **Undo after resolution:** no reopen API exists. The confirmation supports Cancel before committing. A real post-commit Undo remains pending an authorized reopen operation and notification/audit policy. No cosmetic Undo that leaves the server resolved.
3. **Optional resolution note:** existing API requires a non-empty note. The UI retains that rule and explains it. Making the note optional is pending a contract decision.
4. **Independent project manager:** current creator is used. Add an assigned-manager field only if manager and creator must differ.
5. Existing historical blockers are not backfilled with new notifications. They still appear in Blocking others where the current user is responsible and retains access. New events generate notifications.
6. Optional email/push and aged-blocker reminders are not implemented or enabled.

## 4. Verification and acceptance

Verified results: **207 backend tests passed; 39 frontend tests passed; 16 desktop/mobile browser tests passed; production build passed; 102 registered API operations checked.** Automated results are in `verification/`. Backend tests use a separate `office_pms_test` PostgreSQL database. Browser tests use explicit sample mode, not real accounts. Production build has a bundle-size advisory; it is not a build failure.

| Acceptance criterion | Status | Evidence / limit |
|---|---|---|
| Completion and average have distinct formulas | Pass | Shared aggregate unit test: 1/5 = 20% completion and 26% average remain distinct |
| Same metric source across dashboard/project/history | Pass in implementation | Shared API-backed ProgressCard; exact live screenshot discrepancy cannot be reproduced without your database |
| Explain meaning within five seconds | Not user-tested | Plain headline and formula help implemented; no timed usability study claimed |
| Duplicate rows fixed | Partial | Same-ID dedup implemented; same-title different-ID records retained; live cause unconfirmed |
| One task history with no technical field list | Pass | Filtered timeline; desktop/mobile browser checks; raw sequence labels absent |
| Submission links to a daily report | Backend pending | Task submissions have no daily-report relationship in this contract |
| Readable shared tabs | Pass | Shared component and desktop/mobile checks |
| Keyboard tab behavior / linked panel | Pass | Arrow/Home unit test verifies focus, selection and aria-labelledby |
| Exact project/task/tab deep link | Pass | Browser navigation, reload and close-to-project tests |
| Back/Forward through tabs | Implemented | Router query changes create navigation entries; exhaustive history/scroll combinations not tested |
| Existing task filters persist | Implemented | Query parameters retained while opening/closing drawers |
| Bilal is notified when responsible | Pass in backend tests | Creation recipients saved atomically; dashboard/row/banner components implemented |
| Employee or manager reporter notified on resolution | Pass | Real PostgreSQL recipient tests cover both |
| No self notifications / duplicates | Pass | Recipient-set tests and unique-key persistence |
| Failure cannot leave blocker saved without its notifications | Pass | Injected notification failure rolls back blocker creation |
| Users read only their own notifications | Pass | Existing own-inbox guard plus cross-recipient 404 and scoped read-all tests |
| Notification center and full Inbox work | Pass in browser sample mode | Bell opens center; full inbox route and filters verified; real read-all tested separately |
| Confirmation and cancellation | Implemented | Resolve modal retains existing required note; Cancel before request |
| Post-resolution Undo | Pending | Requires reopen contract; no false Undo provided |
| WCAG AA throughout all affected states | Partial | Focus rings, text labels, ARIA and keyboard implemented; comprehensive screen-reader/contrast audit not claimed |

### Manual acceptance scenarios for your installation (not claimed executed)

1. Manager: open the School project, assign Deployment to Abdul Wahab, ensure Bilal is a current senior project member in the permitted specialty. Report a blocker with Bilal responsible. Confirm project route stays selected and both tasks remain separate if two Deployment records exist.
2. Bilal: sign in in another browser profile. Within 30 seconds, confirm unread bell count, blocker message naming actor/task/project, Blocking others card, own-task responsibility signal and exact blocker link. Resolve it with a short note.
3. Abdul Wahab: if he reported it, verify one resolution notification, even though he is both reporter and assignee. Follow it to the resolved, highlighted blocker.
4. Manager: verify resolution notification unless the manager performed the resolution. Repeat with the manager as reporter; verify the manager receives the resolution when Bilal acts.
5. Cancel resolution and verify no change. Attempt another user's notification URL and expect 404. Mark all read as Bilal and confirm the manager's inbox stays unread.
6. Test a long task title on mobile, arrow-key tabs, browser Back/Forward, direct link reload, filtered task list close, network failure + Retry and an empty history filter.

## 5. Final status

| Problem | Heuristics applied | What changed | Backend needs | Status |
|---|---|---|---|---|
| 1. Progress | 1,2,4,10 | Shared completion/average card, status segments, scope timeline | Historical snapshots; live data diagnosis | Implemented, partially verified; historical comparisons pending |
| 2. History | 1,2,6,8 | Unified timeline, filters, deltas, names, loading/retry/empty states | Daily-report relation only if required | Implemented and tested; report linking pending |
| 3. Tabs | 4,6,7,8 | Shared accessible scrolling TabBar and wider drawer | None | Implemented and tested |
| 4. Blockers | 1,3,5,6,9 | Atomic notifications, responsibilities, confirmation | Migration included; reopen and optional-note policy pending | Core flow tested; Undo pending |
| 5. Navigation | 1,3,4,6 | Hierarchical task routes, breadcrumb, linked parent and back | None | Deep links tested; exhaustive scroll/history QA pending |
| 6. Inbox | 1,3,6,9 | Bell panel, grouped feed, read actions, pagination and links | Read-all endpoint included | Implemented and tested; installation still required |
