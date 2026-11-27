> Historical Round 1 document. For the current update, use ROUND_2_AUDIT_AND_VERIFICATION.md and CHANGED_FILES_ROUND_2.md.

# Audit, implementation and verification

## Audit and plan

| Item | Original files and endpoints | Root cause | Implemented approach |
|---|---|---|---|
| 1 Reports | pages/Reports.tsx, WorkflowMenu.tsx, /daily-reports/*, /report-requirements/* | A generic workflow menu exposed unrelated actions together; correction control ignored review state. | Role-specific navigation, personal draft contributions, state-to-action policy, review feedback and full pending queue. |
| 2 Tasks | pages/Tasks.tsx, WorkflowMenu.tsx, task/project/comment/blocker routes | Endpoint catalogue used as the user workflow; repeated record selection. | Contextual TaskDetails with five sections, deep links, prefilled actions, project operations moved to Projects. |
| 3 Progress | pages/Dashboard.tsx, workspace loader, /projects/{id}/progress | Completed-task count was titled Project progress without explicit scope. | CompletionCard with project selector, formula, scope, task-table link and separate API-derived weighted mean progress. |
| 4 Comments | pages/Projects.tsx, task action drawers, /comments/* | Writing and reading opened separate generic forms. | Reusable CommentSection, inline composer, optimistic rollback, timestamps, author-aware controls and confirmation. |
| 5 Team | pages/Team.tsx, services/api.ts, /users | Employee workspace intentionally loaded only the signed-in user; /users correctly requires a manager. | Separate allow-listed directory route, server search/filter/pagination, employee directory component, reusable directory people loader. |
| R1 Task choice | services/choices.ts, /tasks/{id}/assignments, /projects/{id}/members | Report picker offered all visible tasks. | Date checkpoint ownership/membership filtering, no current-owner shortcut, refresh keys and eligibility recheck before create/add-entry. |
| R2 Existing report | Reports.tsx, ActionDrawer.tsx, /daily-reports/requirements/{id} | Generic create action rendered duplicate conflict as a loading failure. | Employee/date requirement lookup, latest report state, preflight existence check and conflict recovery action. |

## Permissions retained

| Actor | Personal reports | Review reports | Manager controls | Directory | Comments |
|---|---|---|---|---|---|
| Junior employee | Own daily draft, submission, feedback; correction after changes requested | None | None | Read-only basic team fields | Current project membership required; edit own; delete own |
| Senior employee | Own daily report and junior contribution links | Assigned junior entries only | None | Read-only basic team fields | Current project membership required; edit own; delete own |
| Admin/Manager | Not granted an employee report workflow | Not granted the senior review permission | Requirements, team status, submitted reports, reviewer assignment | Directory plus existing protected user-management view | Read project discussions; edit own; delete own or others |
| Unauthenticated/inactive session | None | None | None | None | None |

Directory items contain exactly id, full_name, role, seniority, specialty_id, specialty_name. Active employees and managers are included; inactive people are hidden. Existing integer IDs are retained internally. No contact-sharing field exists, so no email/contact fields are returned. The directory does not grant task assignment, review or project membership rights.

The UI uses labelled buttons with pressed state for section navigation rather than an incomplete ARIA tab widget. Existing Radix dialogs retain focus containment, Escape and close behavior. Task discussion drafts prompt before closing/switching section; browser unload warns about unsaved comments. Keyboard posting uses Ctrl/Cmd+Enter. Project-page in-app navigation is not comprehensively guarded for unsaved comments; this remains a manual acceptance consideration.

## Reporting state policy

Implemented in services/reportState.ts:

| State | User-facing action | Important rule |
|---|---|---|
| No report | Write report | One daily report per employee/work date, not per task |
| Latest revision is a draft | Continue draft | Multiple task/general entries belong in that same draft |
| Submitted | View submitted report | No invented delete-draft or report-wide approved state |
| Junior submitted report with changes requested | Revise report | Senior/manager accounts do not inherit this correction permission |

When the draft is open, Submit report is its workflow action; add/edit/remove entries stay beside the draft. The existing backend validates submission eligibility, reviewer availability and contributions again. Server authorization remains authoritative when data changes after rendering.

## Backend verification findings

R1: **Finding A — rejected.** The direct HTTP test supplies a task whose historical owner differs from the report author. The existing backend returns 403: "This task was not assigned to you at the reporting checkpoint for this work date". A historical owner can report earlier work after reassignment and archive. The production reporting services were not changed.

The checkpoint is now for today; for past dates it is the end of that date in the configured office timezone. This frontend targets the app's existing Asia/Karachi setting. Planned coverage is not ownership: only effective assignment events at the checkpoint count. Coverage activation/return behavior is exercised by the existing integration suite. This is not a rule that everybody assigned at any time during a day may report on that task.

R2: a second create for the same requirement returns 409. GET then returns the original daily report. PostgreSQL uniqueness rejects a second report for that requirement. Requirement uniqueness on user/date supplies the daily identity. The UI component test simulates a create conflict after a successful "no existing report" preflight and recovers with Continue draft. A simultaneous two-client PostgreSQL create race was not separately load-tested.

Directory: real session-cookie authentication is exercised against isolated SQLite tables, using the actual get_current_user dependency. Tests check unauthenticated/inactive rejection, employee /users -> 403, response exact allow-list, hidden inactive people, stable pagination, name/specialty search, wildcard escaping, level filtering, read-only methods and limit validation. PostgreSQL also exercises the directory projection through HTTP. SQLite-only tests omit the unrelated PostgreSQL-specific specialty expression index.

Comments: the PostgreSQL HTTP test proves a departed member cannot read project comments (403), while a manager can. Existing server code enforces author-only editing and author-or-manager deletion. Full multi-role edit/delete HTTP permutations were not separately automated. The component test verifies optimistic failure rollback and preserved input.

## Acceptance results

"Verified" below refers to the checks identified here, not a claim of exhaustive security, accessibility or live-user testing.

| Criterion | Result / evidence |
|---|---|
| Junior has no senior/manager report controls | PASS — policy tests, junior component test, desktop/mobile browser checks |
| Senior has personal report and assigned reviews | PASS — role-policy test; assigned queue uses the existing senior API |
| Manager reporting controls are separate | PASS — policy tests and manager report browser checks; no broadened employee rights |
| Contributions are in senior own draft | IMPLEMENTED — list/add/remove contextual controls; advance approval filtering remains pending |
| Role/state correction action | PASS — missing/draft/submitted/changes-requested policy tests |
| Task catch-all removed and five detail sections | PASS — component and browser checks |
| Task deep links | PASS — browser checks preserve task/tab query parameters |
| Contextual task mutations | IMPLEMENTED — task is prefilled; final server validation retained |
| Every action within two clicks from task list | PARTIAL — detail sections take two clicks; deeper mutation forms can take a third click |
| Project-level actions separated | PASS — task component excludes project controls; project details retain member/status controls |
| Clear progress scope and formula | IMPLEMENTED + dashboard browser render check; completion counts use fully paginated workspace lists |
| Average main-task progress distinct | IMPLEMENTED — existing API per project, weighted by main-task count; server average tests pass |
| Empty/error/loading progress states | IMPLEMENTED — no fabricated percent when progress source fails |
| Embedded task/project discussions | PASS — component/browser checks; inherited backend access rules retained |
| Failed comment input retained | PASS — component test |
| Employee directory fields/privacy | PASS — HTTP/database tests and browser checks |
| Names and specialty search/pagination | PASS — directory SQL tests and browser search |
| No employee Active accounts card | PASS — desktop/mobile browser checks |
| R1 current and historical non-archived task filtering | PASS — checkpoint unit tests and backend historical-owner HTTP test |
| R1 complete archived/coverage-labelled picker | PENDING — existing response data insufficient; conservative exclusion documented |
| R2 existing report and race recovery | PASS — UI component test, HTTP duplicate test, PostgreSQL unique guard |
| Every touched failure has a next action | IMPLEMENTED — retry, preserved form input, existing-report action, or manager/date guidance; no exhaustive fault injection |
| WCAG AA across all states | NOT CERTIFIED — focus/keyboard/responsive patterns retained; full contrast/screen-reader audit not performed |

## Backend needs — proposals only, not live endpoints

Only the directory endpoint was authorized for addition and implemented. These proposals are deliberately not registered or called by production UI:

1. A read-only reporting eligibility source, for example GET /daily-reports/eligible-tasks?requirement_id=… . Authenticate the current employee, verify requirement ownership, reuse get_report_checkpoint/get_task_owner_at/was_project_member_at/report_predates_archive, and return only eligible task ID/title, project ID/name, effective assignment timestamp and optional effective coverage context. This should include historically eligible archived work without disclosing other employees' history. Tests must cover same-day reassignment, coverage activation/return, historical archive, exemptions, future dates and unauthorized requirements. Until approved, the UI uses existing history endpoints for non-archived work and explains the archived-work limitation.
2. A read-only eligible-contribution source for a senior's own draft, for example GET /daily-reports/revisions/{revision_id}/eligible-contributions . Return only same-day latest submitted junior entries approved by this senior and valid under the existing contribution rules. Shared reports intentionally exclude private review feedback. Until approved, candidates are labelled as submitted candidates and the existing write endpoint performs eligibility validation.
3. An explicit review deadline field, only if a separate review deadline is a real business rule. The current queue's work date is not presented as a deadline.

No fake production data or invented success response was added for these needs. The existing explicit preview adapter remains sample-only.

## Test results (27 November 2026)

| Check | Result |
|---|---|
| npm test | 36 passed across 5 files |
| npm run build | PASS; advisory for a JavaScript chunk over 500 kB |
| npm run test:browser | 12 passed, desktop and mobile Chromium |
| RUN_PMS_INTEGRATION=1 python -m unittest discover -s tests | 198 passed, including isolated PostgreSQL integration tests |
| python verify_backend_structure.py | PASS; 99 registered operations, no duplicates, required endpoints/41 compatibility schema exports valid |

Browser checks use preview data. Backend tests use generated fixtures and a separate local office_pms_test database. The existing package-lock was retained; verification dependencies matched it. No connection to the user's database, outbound email, deployment or data migration was performed against the user's installation.

## Manual acceptance scenarios

1. Junior: open Reports. Confirm only My report/history. Select a date, continue an existing draft, and verify only eligible work appears. Submit; view feedback. A correction action should appear only after a senior requests changes.
2. Senior: open own report, then Reviews assigned to me. Ensure older pending entries remain visible. Review an entry and return to the same day's own draft to include a permitted contribution. Check rejected candidates preserve the form input.
3. Manager: prepare missing requirements; inspect team status/submitted reports; assign a general-entry reviewer. Confirm no personal-report or senior-review button is granted simply because the user is manager.
4. Tasks: open a task, switch all five sections, refresh its deep link, then use an allowed mutation. Check completed or non-active work does not offer inappropriate progress updates.
5. Discussions: post as a member, edit own comment, cancel and confirm deletion. Try another project without membership. Simulate server failure and verify text remains. Test keyboard posting and Escape with an unsaved task comment.
6. Directory: log in as Abdul Wahab; search Backend; filter Senior; paginate. Confirm no personal email or activation controls. Sign out and verify access stops.
7. Progress: choose All projects, then a named project. Match completed/total against the linked main-task table. Verify subtasks are not double counted. Empty project should show an empty state.

## Final status table

| Item | Heuristics applied | What changed | Backend needs | Status |
|---|---|---|---|---|
| Reports | 1,2,5,6,8,9 | Role areas, state actions, feedback, contextual contributions | Approved-contribution candidate source; optional review deadline | Role/state UI verified; advanced picker backend pending |
| Tasks | 2,4,6,7,8 | Five contextual sections and deep links | None for implemented views | Core UI verified; universal two-click target not fully met |
| Progress | 1,2,6,10 | Explicit scope/formula and separate average | None | Build/browser verified; no live-user data reconciliation |
| Comments | 2,3,4,6,7,9 | Embedded composer, rollback, edit/delete controls | None | Core UI and read-access checks verified; full mutation-role matrix/manual a11y pending |
| Directory | 1,2,5,6,7 | Limited read-only endpoint and searchable team page | None; sharing opt-in would be a separate future feature | Implemented and verified |
| R1 | 5,6,8,9 | Checkpoint-based task choices and submit-time recheck | Archived-work eligibility/coverage labels source | Safe non-archived UI verified; full historical picker pending |
| R2 | 1,5,9 | Existing report actions and duplicate-conflict recovery | None | Implemented and verified within described test scope |
