# Validation boundaries

- Backend source was read to derive the contract and permissions; backend files were not edited.
- The frontend feature catalog maps 89 actions to the supplied 98-operation OpenAPI contract.
- PASS: TypeScript checking and Vite production bundling.
- PASS: 28 tests across 3 component/contract/transport test files.
- Component tests exercise screen rendering, named pickers, report existence checks, theme persistence, command search, unsaved-change warnings and role-specific reporting.
- Contract/transport tests verify request shapes, pagination, cookies, write headers, validation, expired sessions and no automatic retry of ambiguous writes.
- Browser smoke tests are included, but were not completed here: the environment denied Chromium's required local socket operations. Therefore responsive screenshots, full visual review and WCAG conformance are not claimed as verified.
- No live requests were made to the user's FastAPI/PostgreSQL deployment. No database data, emails or migrations were changed.

Run `npm test`, `npm run build`, and optionally `npm run test:browser` on your own computer. See README for the live-account smoke checklist.
