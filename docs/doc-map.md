# Documentation map

This page lists where each section of the documentation goes in the overhaul. The overhaul sorts the
documents by kind (tutorial, how-to, reference, explanation, after [Diátaxis](https://diataxis.fr/)) and
writes them after the Google developer documentation style guide. This page is temporary: you delete it,
and the check that reads it at the end of `tests/test_doc_links.py`, at step 6 of the overhaul.

One rule applies: a section disappears only when it is false or a duplicate, and its row says why.

Each row has one action:

- `move`: the section goes to the new file as it is, then is rewritten there.
- `split`: the section goes to several places; the rows that start with `↳` say where.
- `merge`: the section joins text that the new file already receives.
- `link`: the section becomes a link to the new file.
- `archive`: the document goes to `docs/archive/`, dated, and is no longer kept up to date.
- `drop`: the section disappears. The row gives the reason.
- `keep`: the document stays where it is. This action is for the documents that do not move.

A text after a colon says why, or names the place that already says the same thing.

The **New file** column gives a path that does not exist yet, so it is not a link. The **Kind** column gives
the real kind of the section, which can differ from the folder: the concepts of the user guide go to
`docs/reference/concepts.md` and are explanation. `record` stands for what is outside Diátaxis: backlog,
changelog, pull request template and archived plans.

A translated page keeps the same sections in French and English. The other pages are in English only.

Before you move one of these documents, note that tests or scripts read it by its path:
`docs/architecture.md` (`tests/test_architecture.py`), `docs/deploy.md` (`tests/test_docker.py`),
`docs/security.md` (`tests/test_security_reference.py`), `docs/standards.md`
(`tests/test_standards_conformity.py`), `docs/engineering-standards.md`
(`tests/test_engineering_standards.py`) and `docs/codemap.md` (`scripts/codemap.py`). The code also cites
section numbers of `docs/deploy.md` and `docs/formulas.md`.

## Where each section goes

### README.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `README.md` | (introduction) | planner | explanation | `README.md` | keep |
| `README.md` | Contents | planner | reference | `README.md` | drop: duplicate of README.md's own headings (a table of contents, not needed on one page) |
| `README.md` | Quick start | planner, developer | how-to | `README.md` | keep |
| `README.md` | User documentation | planner | reference | `README.md` | merge: with Documentation below into one index by kind |
| `README.md` | Validation | planner, developer | explanation | `docs/explanation/validation.md` | move |
| `README.md` | Deployment | IT | how-to | `docs/how-to/deploy-remote-stack.md` | link: to docs/deploy.md §1, §2, §4, §5, §6, §9 and the secrets of §3 (moved to deploy-remote-stack.md), the readers of §3 (manage-readers.md), §7 (update-remote-stack.md, publish-images.md, size-memory.md), §8 (publish-images.md) and §10 (set-up-ask-lexicon.md); session durations and the rate limit also in docs/security.md, with the app's lack of a route to the internet; the flow matrix is in docs/it-deployment-guide.md, Flow matrix (reference/deployment.md), and the funnel status command in its Install and start option C (host-on-your-network.md) |
| `README.md` | Documentation | planner, developer | reference | see the rows below | split |
| `README.md` | ↳ the index of the documents and the line under it | planner, developer | reference | `README.md` | merge: with User documentation above into one index by kind |
| `README.md` | ↳ source layout | developer | reference | `docs/reference/modules.md` | move |
| `README.md` | Roadmap | planner | record | see the rows below | split |
| `README.md` | ↳ rows 1 to 9 (features done) | planner | explanation | `README.md` | merge: into the feature list of the introduction |
| `README.md` | ↳ row 10 and the known-gaps sentence | planner | record | `docs/backlog.md` | drop: duplicate of docs/backlog.md, Delay analysis (time impact analysis, MIP 3.7); the index already links the backlog |
| `README.md` | Contributing | developer | how-to | `README.md` | keep |
| `README.md` | Security | IT | explanation | `README.md` | keep |
| `README.md` | Licence | IT | reference | `README.md` | keep |

### CONTRIBUTING.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `CONTRIBUTING.md` | (introduction) | developer | explanation | `CONTRIBUTING.md` | keep |
| `CONTRIBUTING.md` | Setup | developer | how-to | `CONTRIBUTING.md` | keep |
| `CONTRIBUTING.md` | Rules | developer | reference | `CONTRIBUTING.md` | keep |
| `CONTRIBUTING.md` | Readable code | developer | reference | `CONTRIBUTING.md` | keep |
| `CONTRIBUTING.md` | Where a change goes | developer | reference | `CONTRIBUTING.md` | keep |
| `CONTRIBUTING.md` | Verification | developer | how-to | `CONTRIBUTING.md` | keep |
| `CONTRIBUTING.md` | Commits and pull requests | developer | how-to | `CONTRIBUTING.md` | keep |
| `CONTRIBUTING.md` | Documentation | developer | reference | `CONTRIBUTING.md` | keep |
| `CONTRIBUTING.md` | Security | developer | how-to | `CONTRIBUTING.md` | keep |

### SECURITY.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `SECURITY.md` | (whole file) | IT | how-to | `SECURITY.md` | keep |

### .github/pull_request_template.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `.github/pull_request_template.md` | Problem | developer | record | `.github/pull_request_template.md` | keep |
| `.github/pull_request_template.md` | Change | developer | record | `.github/pull_request_template.md` | keep |
| `.github/pull_request_template.md` | Verification | developer | record | `.github/pull_request_template.md` | keep |
| `.github/pull_request_template.md` | Checklist | developer | record | `.github/pull_request_template.md` | keep |

### docs/backlog.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/backlog.md` | (introduction) | developer | record | `docs/backlog.md` | keep |
| `docs/backlog.md` | Proof: get an oracle for what has none | developer | record | `docs/backlog.md` | keep |
| `docs/backlog.md` | DECM conformance | developer | record | `docs/backlog.md` | keep |
| `docs/backlog.md` | CPM: where the engine still differs from P6 23.12 | developer | record | `docs/backlog.md` | keep |
| `docs/backlog.md` | Checks and earned value | developer | record | `docs/backlog.md` | keep |
| `docs/backlog.md` | Delay analysis | developer | record | `docs/backlog.md` | keep |
| `docs/backlog.md` | Dalux exports | developer | record | `docs/backlog.md` | keep |
| `docs/backlog.md` | App | developer | record | `docs/backlog.md` | keep |
| `docs/backlog.md` | Deployment and CI | developer | record | `docs/backlog.md` | keep |
| `docs/backlog.md` | Structure (only once the above is done, at constant output) | developer | record | `docs/backlog.md` | keep |

### docs/deploy.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/deploy.md` | (introduction) | IT | how-to | `docs/how-to/deploy-remote-stack.md` | move |
| `docs/deploy.md` | 1. The host | IT | how-to | `docs/how-to/deploy-remote-stack.md` | move |
| `docs/deploy.md` | 2. Pre-flight (from your PC, once) | IT | how-to | `docs/how-to/deploy-remote-stack.md` | move |
| `docs/deploy.md` | 3. Secrets, sign-in and readers | IT | how-to | see the rows below | split |
| `docs/deploy.md` | ↳ opening paragraph: nothing is a password, readers sign in with a passkey (ADR-0031) | IT | how-to | `docs/how-to/deploy-remote-stack.md` | move |
| `docs/deploy.md` | ↳ internal CA, random values, Pocket ID data, passkey devices, first start of the identity node, URL prefix, Tailscale console | IT | how-to | `docs/how-to/deploy-remote-stack.md` | move |
| `docs/deploy.md` | ↳ readers file, enrol, lost passkey, remove a reader, end sessions | IT | how-to | `docs/how-to/manage-readers.md` | move |
| `docs/deploy.md` | 4. Files on the host | IT | how-to | `docs/how-to/deploy-remote-stack.md` | move |
| `docs/deploy.md` | 5. The exports folder | IT | how-to | `docs/how-to/deploy-remote-stack.md` | move |
| `docs/deploy.md` | 6. Create the project | IT | how-to | `docs/how-to/deploy-remote-stack.md` | move |
| `docs/deploy.md` | 7. Update, rollback, change a secret | IT | how-to | see the rows below | split |
| `docs/deploy.md` | ↳ opening table (update, rollback, change a secret) | IT | how-to | `docs/how-to/update-remote-stack.md` | move |
| `docs/deploy.md` | ↳ Pinning and upgrading the image | IT | how-to | `docs/how-to/update-remote-stack.md` | move |
| `docs/deploy.md` | ↳ paragraph: how a release is cut | developer | how-to | `docs/how-to/publish-images.md` | move |
| `docs/deploy.md` | ↳ paragraphs Memory and Files read at once | IT | how-to | `docs/how-to/size-memory.md` | move |
| `docs/deploy.md` | 8. Image on Docker Hub | IT, developer | how-to | `docs/how-to/publish-images.md` | move |
| `docs/deploy.md` | 9. Security checklist | IT | how-to | `docs/how-to/deploy-remote-stack.md` | move |
| `docs/deploy.md` | 10. The Gantt "Ask" field | IT | how-to | see the rows below | split |
| `docs/deploy.md` | ↳ opening paragraph on what the field does | planner | explanation | `docs/explanation/ask-field.md` | merge: with docs/architecture.md, The Gantt "Ask" field |
| `docs/deploy.md` | ↳ lexicon folder, lexicon-init, when to run it | IT | how-to | `docs/how-to/set-up-ask-lexicon.md` | move |
| `docs/deploy.md` | ↳ last paragraphs: no word kept, the language model measured | developer | explanation | `docs/explanation/ask-field.md` | merge: with docs/architecture.md, The Gantt "Ask" field (which sends the reader here for the figures) |
| `docs/deploy.md` | 11. Troubleshooting | IT | how-to | `docs/how-to/troubleshoot-deployment.md` | move |
| `docs/deploy.md` | 12. The logs machine | IT | how-to | `docs/how-to/send-logs-to-second-machine.md` | move |
| `docs/deploy.md` | 13. Two virtual machines | IT | how-to | `docs/how-to/run-on-two-machines.md` | move |

### docs/report.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/report.md` | (introduction) | planner, developer | reference | `docs/reference/report.md` | move |
| `docs/report.md` | Parts | developer | reference | `docs/reference/report.md` | move |
| `docs/report.md` | The two periods | planner | reference | `docs/reference/report.md` | move |
| `docs/report.md` | Add a section | developer | how-to | `docs/how-to/add-a-report-section.md` | move |
| `docs/report.md` | The layout file | planner, developer | reference | `docs/reference/report.md` | move |
| `docs/report.md` | Rules it applies | planner | reference | `docs/reference/report.md` | move |
| `docs/report.md` | Limits | planner | reference | `docs/reference/report.md` | move |

### docs/standards.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/standards.md` | (introduction) | planner | reference | `docs/reference/standards.md` | move |
| `docs/standards.md` | Same check, several definitions | planner, developer | reference | `docs/reference/standards.md` | move |
| `docs/standards.md` | P6 Check Schedule (P6 Professional 24: 17 checks, 18 report lines) | planner | reference | see the rows below | split |
| `docs/standards.md` | ↳ opening text and the table of checks | planner | reference | `docs/reference/standards.md` | move |
| `docs/standards.md` | ↳ Comparing with a P6 Check Schedule report | planner | how-to | `docs/how-to/compare-p6-check-schedule-report.md` | move |
| `docs/standards.md` | DCMA DECM v8.0, Guideline 6 (schedule) | planner, developer | reference | `docs/reference/standards.md` | move |
| `docs/standards.md` | DCMA 14-Point (legacy) | planner, developer | reference | `docs/reference/standards.md` | move |
| `docs/standards.md` | Integrity | planner, developer | reference | `docs/reference/standards.md` | move |
| `docs/standards.md` | Your own standard | planner, developer | reference | `docs/reference/standards.md` | move |
| `docs/standards.md` | Out of scope for now (research notes, Oct 2026) | planner, developer | reference | `docs/reference/standards.md` | move |
| `docs/standards.md` | Forensic reading (not a check) | planner, developer | reference | `docs/reference/standards.md` | move |
| `docs/standards.md` | Sources | planner, developer | reference | `docs/reference/standards.md` | move |

### docs/security.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/security.md` | (introduction) | IT | reference | `docs/reference/security.md` | move |
| `docs/security.md` | Who may do what (8.1.1, 8.1.2) | IT | reference | `docs/reference/security.md` | move |
| `docs/security.md` | What the data is (14.1.1, 14.1.2) | IT | reference | `docs/reference/security.md` | move |
| `docs/security.md` | Keys and secrets (11.1.1, 11.1.2, 13.3.4) | IT | reference | `docs/reference/security.md` | move |
| `docs/security.md` | What is logged (16.1.1, 16.2.3) | IT | reference | `docs/reference/security.md` | move |
| `docs/security.md` | Limits (2.1.3, 6.1.1, 15.1.3) | IT | reference | `docs/reference/security.md` | move |
| `docs/security.md` | Connections (12.3.3, 13.1.1) | IT | reference | `docs/reference/security.md` | move |
| `docs/security.md` | One physical machine (ANSSI-PA-066) | IT | explanation | `docs/reference/security.md` | move |

### docs/engineering-standards.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/engineering-standards.md` | (introduction) | developer | reference | `docs/reference/engineering-standards.md` | move |
| `docs/engineering-standards.md` | 1. How a rule is written | developer | reference | `docs/reference/engineering-standards.md` | move |
| `docs/engineering-standards.md` | 2. Evidence and decisions | developer | reference | `docs/reference/engineering-standards.md` | move |
| `docs/engineering-standards.md` | 3. Domain | developer | reference | `docs/reference/engineering-standards.md` | move |
| `docs/engineering-standards.md` | 4. Architecture | developer | reference | `docs/reference/engineering-standards.md` | move |
| `docs/engineering-standards.md` | 5. Code design and readability | developer | reference | `docs/reference/engineering-standards.md` | move |
| `docs/engineering-standards.md` | 6. Tests | developer | reference | `docs/reference/engineering-standards.md` | move |
| `docs/engineering-standards.md` | 7. Security | developer | reference | `docs/reference/engineering-standards.md` | move |
| `docs/engineering-standards.md` | 8. Delivery | developer | reference | `docs/reference/engineering-standards.md` | move |
| `docs/engineering-standards.md` | 9. Data privacy | developer | reference | `docs/reference/engineering-standards.md` | move |
| `docs/engineering-standards.md` | 10. Rule → guard matrix, and where sources differ | developer | reference | `docs/reference/engineering-standards.md` | move |
| `docs/engineering-standards.md` | 11. Adopted, not enforced | developer | reference | `docs/reference/engineering-standards.md` | move |

### docs/formulas.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/formulas.md` | (introduction) | planner, developer | reference | `docs/reference/formulas.md` | move |
| `docs/formulas.md` | 1. Conventions | planner, developer | reference | `docs/reference/formulas.md` | move |
| `docs/formulas.md` | 2. Standards | planner, developer | reference | `docs/reference/formulas.md` | move |
| `docs/formulas.md` | 3. Earned value (analysis/baseline.py, analysis/evm.py) | planner, developer | reference | `docs/reference/formulas.md` | move |
| `docs/formulas.md` | 4. Progress (analysis/progress.py, store.py) | planner, developer | reference | `docs/reference/formulas.md` | move |
| `docs/formulas.md` | 5. Changelog (analysis/changelog.py) | planner, developer | reference | `docs/reference/formulas.md` | move |
| `docs/formulas.md` | 6. CPM output compared with P6 (analysis/cpm.py `compare_with_stored`, `compare_assignments`) | planner, developer | reference | `docs/reference/formulas.md` | move |
| `docs/formulas.md` | 7. Known limits | planner, developer | reference | `docs/reference/formulas.md` | move |

### docs/formula-sheet.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/formula-sheet.md` | (introduction) | planner | reference | `docs/reference/formula-sheet.md` | move |
| `docs/formula-sheet.md` | How to read this sheet | planner | reference | `docs/reference/formula-sheet.md` | move |
| `docs/formula-sheet.md` | P6 Check Schedule | planner | reference | `docs/reference/formula-sheet.md` | move |
| `docs/formula-sheet.md` | DCMA DECM v8.0 | planner | reference | `docs/reference/formula-sheet.md` | move |
| `docs/formula-sheet.md` | DCMA 14-Point | planner | reference | `docs/reference/formula-sheet.md` | move |
| `docs/formula-sheet.md` | Integrity | planner | reference | `docs/reference/formula-sheet.md` | move |
| `docs/formula-sheet.md` | Rules for a custom standard | planner | reference | `docs/reference/formula-sheet.md` | move |
| `docs/formula-sheet.md` | Standard score | planner | reference | `docs/reference/formula-sheet.md` | move |
| `docs/formula-sheet.md` | Recalculation | planner | reference | `docs/reference/formula-sheet.md` | move |
| `docs/formula-sheet.md` | Changelog | planner | reference | `docs/reference/formula-sheet.md` | move |
| `docs/formula-sheet.md` | Delay analysis | planner | reference | `docs/reference/formula-sheet.md` | move |
| `docs/formula-sheet.md` | Earned value and Earned Schedule | planner | reference | `docs/reference/formula-sheet.md` | move |
| `docs/formula-sheet.md` | Milestone trend | planner | reference | `docs/reference/formula-sheet.md` | move |
| `docs/formula-sheet.md` | PPC and progress | planner | reference | `docs/reference/formula-sheet.md` | move |
| `docs/formula-sheet.md` | Overview and Gantt figures | planner | reference | `docs/reference/formula-sheet.md` | move |
| `docs/formula-sheet.md` | Ask | planner | reference | `docs/reference/formula-sheet.md` | move |
| `docs/formula-sheet.md` | Other numbers on the pages | planner | reference | `docs/reference/formula-sheet.md` | move |

### docs/formula-sheet.fr.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/formula-sheet.fr.md` | (introduction) | planner | reference | `docs/reference/formula-sheet.fr.md` | move |
| `docs/formula-sheet.fr.md` | Comment lire cette fiche | planner | reference | `docs/reference/formula-sheet.fr.md` | move |
| `docs/formula-sheet.fr.md` | P6 Check Schedule | planner | reference | `docs/reference/formula-sheet.fr.md` | move |
| `docs/formula-sheet.fr.md` | DCMA DECM v8.0 | planner | reference | `docs/reference/formula-sheet.fr.md` | move |
| `docs/formula-sheet.fr.md` | DCMA 14-Point | planner | reference | `docs/reference/formula-sheet.fr.md` | move |
| `docs/formula-sheet.fr.md` | Integrity | planner | reference | `docs/reference/formula-sheet.fr.md` | move |
| `docs/formula-sheet.fr.md` | Règles pour un standard personnalisé | planner | reference | `docs/reference/formula-sheet.fr.md` | move |
| `docs/formula-sheet.fr.md` | Score des standards | planner | reference | `docs/reference/formula-sheet.fr.md` | move |
| `docs/formula-sheet.fr.md` | Recalcul | planner | reference | `docs/reference/formula-sheet.fr.md` | move |
| `docs/formula-sheet.fr.md` | Journal des modifications | planner | reference | `docs/reference/formula-sheet.fr.md` | move |
| `docs/formula-sheet.fr.md` | Analyse des retards | planner | reference | `docs/reference/formula-sheet.fr.md` | move |
| `docs/formula-sheet.fr.md` | Valeur acquise et Earned Schedule | planner | reference | `docs/reference/formula-sheet.fr.md` | move |
| `docs/formula-sheet.fr.md` | Tendance des jalons | planner | reference | `docs/reference/formula-sheet.fr.md` | move |
| `docs/formula-sheet.fr.md` | PPC et avancement | planner | reference | `docs/reference/formula-sheet.fr.md` | move |
| `docs/formula-sheet.fr.md` | Chiffres des pages Overview et Gantt | planner | reference | `docs/reference/formula-sheet.fr.md` | move |
| `docs/formula-sheet.fr.md` | Ask | planner | reference | `docs/reference/formula-sheet.fr.md` | move |
| `docs/formula-sheet.fr.md` | Autres chiffres des pages | planner | reference | `docs/reference/formula-sheet.fr.md` | move |

### docs/user-guide.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/user-guide.md` | (introduction) | planner | tutorial | `docs/tutorials/first-analysis.md` | merge: the language link and the list of parts become the page's own header |
| `docs/user-guide.md` | About this guide | planner | tutorial | `docs/tutorials/first-analysis.md` | move |
| `docs/user-guide.md` | Concepts | planner | explanation | `docs/reference/concepts.md` | move |
| `docs/user-guide.md` | Getting started | planner | tutorial | `docs/tutorials/first-analysis.md` | move |
| `docs/user-guide.md` | Tasks | planner | how-to | see the rows below | split |
| `docs/user-guide.md` | ↳ opening paragraph | planner | how-to | `docs/how-to/load-files-and-baseline.md` | merge: into the prerequisites of each how-to page split from this section (the commands use the demo series of docs/tutorials/first-analysis.md; replace the paths with your own; every option is in docs/reference/command-line.md) |
| `docs/user-guide.md` | ↳ Load files and choose the baseline | planner | how-to | `docs/how-to/load-files-and-baseline.md` | move |
| `docs/user-guide.md` | ↳ Check schedule health against a standard | planner | how-to | `docs/how-to/check-schedule-health.md` | move |
| `docs/user-guide.md` | ↳ Audit one check | planner | how-to | `docs/how-to/check-schedule-health.md` | move |
| `docs/user-guide.md` | ↳ Recalculate like P6 and read the differences | planner | how-to | `docs/how-to/compare-with-p6.md` | move |
| `docs/user-guide.md` | ↳ Compare two updates | planner | how-to | `docs/how-to/compare-two-exports.md` | move |
| `docs/user-guide.md` | ↳ Read the delay analysis | planner | how-to | `docs/how-to/read-delay-analysis.md` | move |
| `docs/user-guide.md` | ↳ Follow earned value | planner | how-to | `docs/how-to/follow-progress.md` | move |
| `docs/user-guide.md` | ↳ Follow milestones | planner | how-to | `docs/how-to/follow-progress.md` | move |
| `docs/user-guide.md` | ↳ Measure PPC | planner | how-to | `docs/how-to/follow-progress.md` | move |
| `docs/user-guide.md` | ↳ Build a weekly or monthly report | planner | how-to | `docs/how-to/build-a-report.md` | move |
| `docs/user-guide.md` | ↳ Explore the Gantt and ask the schedule | planner | how-to | `docs/how-to/explore-the-gantt.md` | move |
| `docs/user-guide.md` | ↳ Tasks in a period | planner | how-to | `docs/how-to/explore-the-gantt.md` | move |
| `docs/user-guide.md` | ↳ Driving tasks | planner | how-to | `docs/how-to/explore-the-gantt.md` | move |
| `docs/user-guide.md` | ↳ Driving relationships | planner | how-to | `docs/how-to/explore-the-gantt.md` | move |
| `docs/user-guide.md` | ↳ Export for Power BI and download anonymised data | planner | how-to | `docs/how-to/export-and-anonymize.md` | move |
| `docs/user-guide.md` | ↳ Write your own standard in TOML | planner | how-to | `docs/how-to/write-your-own-standard.md` | move |
| `docs/user-guide.md` | ↳ Compare xerscope with P6 | planner | how-to | `docs/how-to/compare-with-p6.md` | move |
| `docs/user-guide.md` | ↳ Run with the local Docker image | planner, IT | how-to | `docs/how-to/host-on-your-network.md` | merge: with docs/it-deployment-guide.md, Install and start option B; what only this section says (baselines subfolder, command in the image) is kept |
| `docs/user-guide.md` | Reference | planner | reference | see the rows below | split |
| `docs/user-guide.md` | ↳ opening paragraph | planner | reference | `docs/reference/command-line.md` | merge: into the introductions of command-line, web-app and settings |
| `docs/user-guide.md` | ↳ Command line | planner | reference | `docs/reference/command-line.md` | move |
| `docs/user-guide.md` | ↳ Web app | planner | reference | `docs/reference/web-app.md` | move |
| `docs/user-guide.md` | ↳ Environment variables | planner, IT | reference | `docs/reference/settings.md` | move |
| `docs/user-guide.md` | ↳ Standards | planner | reference | `docs/reference/concepts.md` | move |
| `docs/user-guide.md` | ↳ Fixed values and sizes | planner | reference | `docs/reference/settings.md` | move |
| `docs/user-guide.md` | Troubleshooting | planner | how-to | `docs/how-to/troubleshoot.md` | move |
| `docs/user-guide.md` | Limits | planner | reference | `docs/reference/limits.md` | move |
| `docs/user-guide.md` | Glossary and related documents | planner | reference | see the rows below | split |
| `docs/user-guide.md` | ↳ opening paragraph | planner | reference | `docs/reference/glossary.md` | merge: into the introduction of the glossary; its mention of the related documents goes with them (README index) |
| `docs/user-guide.md` | ↳ Glossary | planner | reference | `docs/reference/glossary.md` | move |
| `docs/user-guide.md` | ↳ Related documents | planner | reference | `README.md` | drop: duplicate of README.md, User documentation and Documentation (every document listed there is in one of the two tables or the line under them) |

### docs/user-guide.fr.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/user-guide.fr.md` | (introduction) | planner | tutorial | `docs/tutorials/first-analysis.fr.md` | merge: the language link and the list of parts become the page's own header |
| `docs/user-guide.fr.md` | À propos de ce guide | planner | tutorial | `docs/tutorials/first-analysis.fr.md` | move |
| `docs/user-guide.fr.md` | Concepts | planner | explanation | `docs/reference/concepts.fr.md` | move |
| `docs/user-guide.fr.md` | Premiers pas | planner | tutorial | `docs/tutorials/first-analysis.fr.md` | move |
| `docs/user-guide.fr.md` | Guides pratiques | planner | how-to | see the rows below | split |
| `docs/user-guide.fr.md` | ↳ opening paragraph | planner | how-to | `docs/how-to/load-files-and-baseline.fr.md` | merge: into the prerequisites of each how-to page split from this section (the commands use the demo series of docs/tutorials/first-analysis.fr.md; replace the paths with your own; every option is in docs/reference/command-line.fr.md) |
| `docs/user-guide.fr.md` | ↳ Charger des fichiers et choisir la Baseline | planner | how-to | `docs/how-to/load-files-and-baseline.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Contrôler la santé du planning selon un standard | planner | how-to | `docs/how-to/check-schedule-health.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Auditer un contrôle | planner | how-to | `docs/how-to/check-schedule-health.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Recalculer comme P6 et lire les différences | planner | how-to | `docs/how-to/compare-with-p6.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Comparer deux mises à jour | planner | how-to | `docs/how-to/compare-two-exports.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Lire l'analyse des retards | planner | how-to | `docs/how-to/read-delay-analysis.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Suivre la valeur acquise | planner | how-to | `docs/how-to/follow-progress.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Suivre les jalons | planner | how-to | `docs/how-to/follow-progress.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Mesurer le PPC | planner | how-to | `docs/how-to/follow-progress.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Construire un rapport hebdomadaire ou mensuel | planner | how-to | `docs/how-to/build-a-report.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Explorer le Gantt et interroger le planning | planner | how-to | `docs/how-to/explore-the-gantt.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Tâches dans une période | planner | how-to | `docs/how-to/explore-the-gantt.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Tâches directrices (Driving) | planner | how-to | `docs/how-to/explore-the-gantt.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Liens directeurs (Driving) | planner | how-to | `docs/how-to/explore-the-gantt.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Exporter pour Power BI et télécharger des données anonymisées | planner | how-to | `docs/how-to/export-and-anonymize.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Écrire votre propre standard en TOML | planner | how-to | `docs/how-to/write-your-own-standard.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Comparer xerscope avec P6 | planner | how-to | `docs/how-to/compare-with-p6.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Exécuter avec l'image Docker locale | planner, IT | how-to | `docs/how-to/host-on-your-network.fr.md` | merge: with docs/it-deployment-guide.fr.md, Installer et démarrer l'option B; what only this section says (baselines subfolder, command in the image) is kept |
| `docs/user-guide.fr.md` | Référence | planner | reference | see the rows below | split |
| `docs/user-guide.fr.md` | ↳ opening paragraph | planner | reference | `docs/reference/command-line.fr.md` | merge: into the introductions of command-line, web-app and settings |
| `docs/user-guide.fr.md` | ↳ Ligne de commande | planner | reference | `docs/reference/command-line.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Application web | planner | reference | `docs/reference/web-app.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Variables d'environnement | planner, IT | reference | `docs/reference/settings.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Standards | planner | reference | `docs/reference/concepts.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Valeurs fixes et tailles | planner | reference | `docs/reference/settings.fr.md` | move |
| `docs/user-guide.fr.md` | Dépannage | planner | how-to | `docs/how-to/troubleshoot.fr.md` | move |
| `docs/user-guide.fr.md` | Limites | planner | reference | `docs/reference/limits.fr.md` | move |
| `docs/user-guide.fr.md` | Glossaire et documents associés | planner | reference | see the rows below | split |
| `docs/user-guide.fr.md` | ↳ opening paragraph | planner | reference | `docs/reference/glossary.fr.md` | merge: into the introduction of the glossary; its mention of the related documents goes with them (README index) |
| `docs/user-guide.fr.md` | ↳ Glossaire | planner | reference | `docs/reference/glossary.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Documents associés | planner | reference | `README.md` | drop: duplicate of README.md, User documentation and Documentation (every document listed there is in one of the two tables or the line under them) |

### docs/whats-new.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/whats-new.md` | (whole file) | planner, IT | explanation | `docs/whats-new.md` | keep |

### docs/whats-new.fr.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/whats-new.fr.md` | (whole file) | planner, IT | explanation | `docs/whats-new.fr.md` | keep |

### docs/it-deployment-guide.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/it-deployment-guide.md` | (introduction) | IT | explanation | `docs/explanation/deployment-security.md` | move |
| `docs/it-deployment-guide.md` | Purpose, audience and status | IT | explanation | see the rows below | split |
| `docs/it-deployment-guide.md` | ↳ opening paragraphs and status words | IT | explanation | `docs/explanation/deployment-security.md` | move |
| `docs/it-deployment-guide.md` | ↳ Deployment options and their test status | IT | explanation | `docs/explanation/deployment-security.md` | move |
| `docs/it-deployment-guide.md` | ↳ Versions | IT | reference | `docs/reference/deployment.md` | move |
| `docs/it-deployment-guide.md` | System summary | IT | explanation | see the rows below | split |
| `docs/it-deployment-guide.md` | ↳ opening paragraph | IT | explanation | `docs/explanation/deployment-security.md` | move |
| `docs/it-deployment-guide.md` | ↳ Components, users and data | IT | explanation | `docs/explanation/deployment-security.md` | move |
| `docs/it-deployment-guide.md` | ↳ What is stored, and where | IT | reference | `docs/reference/deployment.md` | move |
| `docs/it-deployment-guide.md` | ↳ Personal data in an export | IT | explanation | `docs/explanation/deployment-security.md` | move |
| `docs/it-deployment-guide.md` | Regulatory frame and accreditation inputs | IT | explanation | `docs/explanation/deployment-security.md` | move |
| `docs/it-deployment-guide.md` | Architecture | IT | reference | `docs/reference/deployment.md` | move |
| `docs/it-deployment-guide.md` | Flow matrix | IT | reference | `docs/reference/deployment.md` | move |
| `docs/it-deployment-guide.md` | Accounts, authentication, sessions and secrets | IT | reference | see the rows below | split |
| `docs/it-deployment-guide.md` | ↳ opening sentence | IT | reference | `docs/reference/deployment.md` | move |
| `docs/it-deployment-guide.md` | ↳ Accounts and system users | IT | reference | `docs/reference/deployment.md` | move |
| `docs/it-deployment-guide.md` | ↳ Authentication and sessions | IT | reference | `docs/reference/deployment.md` | move |
| `docs/it-deployment-guide.md` | ↳ Secrets | IT | reference | `docs/reference/deployment.md` | move |
| `docs/it-deployment-guide.md` | ↳ Settings read by the app | planner, IT | reference | `docs/reference/settings.md` | merge: with docs/user-guide.md, Environment variables (same variables); the rows only one of the two has are kept |
| `docs/it-deployment-guide.md` | ↳ Settings of option C | IT | reference | `docs/reference/settings.md` | move |
| `docs/it-deployment-guide.md` | Container hardening against ANSSI-FT-082 | IT | explanation | see the rows below | split |
| `docs/it-deployment-guide.md` | ↳ opening paragraph | IT | explanation | `docs/explanation/deployment-security.md` | move |
| `docs/it-deployment-guide.md` | ↳ Recommendation by recommendation | IT | explanation | `docs/explanation/deployment-security.md` | move |
| `docs/it-deployment-guide.md` | ↳ Resource limits and storage per service | IT | reference | `docs/reference/deployment.md` | move |
| `docs/it-deployment-guide.md` | ↳ What stays with the host and the Docker service | IT | explanation | `docs/explanation/deployment-security.md` | move |
| `docs/it-deployment-guide.md` | Origin and integrity of images and dependencies | IT | explanation | `docs/explanation/deployment-security.md` | move |
| `docs/it-deployment-guide.md` | Procedures | IT | how-to | see the rows below | split |
| `docs/it-deployment-guide.md` | ↳ opening sentences | IT | how-to | `docs/how-to/host-on-your-network.md` | move |
| `docs/it-deployment-guide.md` | ↳ Install and start option A | IT | how-to | `docs/how-to/host-on-your-network.md` | move |
| `docs/it-deployment-guide.md` | ↳ Install and start option B | IT | how-to | `docs/how-to/host-on-your-network.md` | move |
| `docs/it-deployment-guide.md` | ↳ Install and start option C | IT | how-to | `docs/how-to/host-on-your-network.md` | move |
| `docs/it-deployment-guide.md` | ↳ Stop the app or change a setting | IT | how-to | `docs/how-to/host-on-your-network.md` | move |
| `docs/it-deployment-guide.md` | ↳ Check the health | IT | how-to | `docs/how-to/host-on-your-network.md` | move |
| `docs/it-deployment-guide.md` | ↳ Update and roll back | IT | how-to | `docs/how-to/host-on-your-network.md` | move |
| `docs/it-deployment-guide.md` | ↳ Import the images into an internal registry | IT | how-to | `docs/how-to/host-on-your-network.md` | move |
| `docs/it-deployment-guide.md` | ↳ Back up and restore | IT | how-to | `docs/how-to/back-up-and-restore.md` | move |
| `docs/it-deployment-guide.md` | ↳ Remove the application | IT | how-to | `docs/how-to/host-on-your-network.md` | move |
| `docs/it-deployment-guide.md` | Logging | IT | reference | `docs/reference/deployment.md` | move |
| `docs/it-deployment-guide.md` | Known gaps and residual risks | IT | explanation | `docs/explanation/deployment-security.md` | move |
| `docs/it-deployment-guide.md` | References | IT | explanation | `docs/explanation/deployment-security.md` | move |

### docs/it-deployment-guide.fr.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/it-deployment-guide.fr.md` | (introduction) | IT | explanation | `docs/explanation/deployment-security.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | Objet, public et statut | IT | explanation | see the rows below | split |
| `docs/it-deployment-guide.fr.md` | ↳ opening paragraphs and status words | IT | explanation | `docs/explanation/deployment-security.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | ↳ Options de déploiement et état de leurs tests | IT | explanation | `docs/explanation/deployment-security.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | ↳ Versions | IT | reference | `docs/reference/deployment.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | Présentation du système | IT | explanation | see the rows below | split |
| `docs/it-deployment-guide.fr.md` | ↳ opening paragraph | IT | explanation | `docs/explanation/deployment-security.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | ↳ Composants, utilisateurs et données | IT | explanation | `docs/explanation/deployment-security.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | ↳ Ce qui est stocké, et où | IT | reference | `docs/reference/deployment.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | ↳ Données personnelles dans un export | IT | explanation | `docs/explanation/deployment-security.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | Cadre réglementaire et éléments pour l'homologation | IT | explanation | `docs/explanation/deployment-security.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | Architecture | IT | reference | `docs/reference/deployment.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | Matrice de flux | IT | reference | `docs/reference/deployment.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | Comptes, authentification, sessions et secrets | IT | reference | see the rows below | split |
| `docs/it-deployment-guide.fr.md` | ↳ opening sentence | IT | reference | `docs/reference/deployment.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | ↳ Comptes et utilisateurs système | IT | reference | `docs/reference/deployment.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | ↳ Authentification et sessions | IT | reference | `docs/reference/deployment.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | ↳ Secrets | IT | reference | `docs/reference/deployment.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | ↳ Réglages lus par l'application | planner, IT | reference | `docs/reference/settings.fr.md` | merge: with docs/user-guide.fr.md, Variables d'environnement (same variables); the rows only one of the two has are kept |
| `docs/it-deployment-guide.fr.md` | ↳ Réglages de l'option C | IT | reference | `docs/reference/settings.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | Durcissement des conteneurs au regard d'ANSSI-FT-082 | IT | explanation | see the rows below | split |
| `docs/it-deployment-guide.fr.md` | ↳ opening paragraph | IT | explanation | `docs/explanation/deployment-security.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | ↳ Recommandation par recommandation | IT | explanation | `docs/explanation/deployment-security.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | ↳ Limites de ressources et stockage par service | IT | reference | `docs/reference/deployment.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | ↳ Ce qui relève de l'hôte et du service Docker | IT | explanation | `docs/explanation/deployment-security.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | Origine et intégrité des images et des dépendances | IT | explanation | `docs/explanation/deployment-security.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | Procédures | IT | how-to | see the rows below | split |
| `docs/it-deployment-guide.fr.md` | ↳ opening sentences | IT | how-to | `docs/how-to/host-on-your-network.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | ↳ Installer et démarrer l'option A | IT | how-to | `docs/how-to/host-on-your-network.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | ↳ Installer et démarrer l'option B | IT | how-to | `docs/how-to/host-on-your-network.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | ↳ Installer et démarrer l'option C | IT | how-to | `docs/how-to/host-on-your-network.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | ↳ Arrêter l'application ou modifier un réglage | IT | how-to | `docs/how-to/host-on-your-network.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | ↳ Vérifier l'état de santé | IT | how-to | `docs/how-to/host-on-your-network.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | ↳ Mettre à jour et revenir en arrière | IT | how-to | `docs/how-to/host-on-your-network.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | ↳ Importer les images dans un registre interne | IT | how-to | `docs/how-to/host-on-your-network.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | ↳ Sauvegarder et restaurer | IT | how-to | `docs/how-to/back-up-and-restore.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | ↳ Supprimer l'application | IT | how-to | `docs/how-to/host-on-your-network.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | Journalisation | IT | reference | `docs/reference/deployment.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | Écarts connus et risques résiduels | IT | explanation | `docs/explanation/deployment-security.fr.md` | move |
| `docs/it-deployment-guide.fr.md` | Références | IT | explanation | `docs/explanation/deployment-security.fr.md` | move |

### docs/cpm.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/cpm.md` | (introduction) | developer | explanation | `docs/explanation/cpm-engine.md` | move |
| `docs/cpm.md` | Validation | developer | explanation | `docs/explanation/cpm-engine.md` | move |
| `docs/cpm.md` | Time: `TimeAxis` (`xer/calendar.py`) | developer | explanation | `docs/explanation/cpm-engine.md` | move |
| `docs/cpm.md` | Options read from the file (P6 Professional 24, Schedule Options › General) | developer | explanation | `docs/explanation/cpm-engine.md` | move |
| `docs/cpm.md` | Algorithm | developer | explanation | `docs/explanation/cpm-engine.md` | move |
| `docs/cpm.md` | Snapping: how a computed instant is written | developer | explanation | `docs/explanation/cpm-engine.md` | move |
| `docs/cpm.md` | Conventions no reference file settles | developer | explanation | `docs/explanation/cpm-engine.md` | move |
| `docs/cpm.md` | Property tests | developer | explanation | `docs/explanation/cpm-engine.md` | move |
| `docs/cpm.md` | Critical path test | developer | explanation | `docs/explanation/cpm-engine.md` | move |
| `docs/cpm.md` | Not modelled | developer | explanation | `docs/explanation/cpm-engine.md` | move |
| `docs/cpm.md` | Performance | developer | explanation | `docs/explanation/cpm-engine.md` | move |

### docs/architecture.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/architecture.md` | (introduction) | developer | explanation | `docs/explanation/architecture.md` | move |
| `docs/architecture.md` | 1. `xer/parser.py`: the file format | developer | explanation | see the rows below | split |
| `docs/architecture.md` | ↳ the reasons and contracts | developer | explanation | `docs/explanation/architecture.md` | move |
| `docs/architecture.md` | ↳ the module, function and test lists | developer | reference | `docs/reference/modules.md` | move |
| `docs/architecture.md` | 2. `xer/model.py`: what P6 means | developer | explanation | see the rows below | split |
| `docs/architecture.md` | ↳ the reasons and contracts | developer | explanation | `docs/explanation/architecture.md` | move |
| `docs/architecture.md` | ↳ the module, function and test lists | developer | reference | `docs/reference/modules.md` | move |
| `docs/architecture.md` | 3. `xer/calendar.py`: working time | developer | explanation | see the rows below | split |
| `docs/architecture.md` | ↳ the reasons and contracts | developer | explanation | `docs/explanation/architecture.md` | move |
| `docs/architecture.md` | ↳ the module, function and test lists | developer | reference | `docs/reference/modules.md` | move |
| `docs/architecture.md` | 4. `store.py`: the weekly series | developer | explanation | see the rows below | split |
| `docs/architecture.md` | ↳ the reasons and contracts | developer | explanation | `docs/explanation/architecture.md` | move |
| `docs/architecture.md` | ↳ the module, function and test lists | developer | reference | `docs/reference/modules.md` | move |
| `docs/architecture.md` | 5. `analysis/`: everything computed | developer | reference | see the rows below | split |
| `docs/architecture.md` | ↳ module tables | developer | reference | `docs/reference/modules.md` | move |
| `docs/architecture.md` | ↳ the reasons (baseline sources, why explicit functions plus TOML) | developer | explanation | `docs/explanation/architecture.md` | move |
| `docs/architecture.md` | ↳ the module list of `analysis/ask/` and the files of `standards/` | developer | reference | `docs/reference/modules.md` | move |
| `docs/architecture.md` | ↳ layer rules: what each package imports (`LAYERS` in tests/test_architecture.py holds the same list) | developer | explanation | `docs/explanation/architecture.md` | move |
| `docs/architecture.md` | ↳ "Outside `analysis/`": the modules and what each holds (`config.py`, `export.py`, `csv_safe.py`, `dalux/`, `sample.py`, `anonymize.py`) | developer | reference | `docs/reference/modules.md` | move |
| `docs/architecture.md` | ↳ "Outside `analysis/`": the contracts of `anonymize.py` (allowlist, codes, leak check), `csv_safe.py` and `dalux/` | developer | explanation | `docs/explanation/architecture.md` | move |
| `docs/architecture.md` | ↳ `verify/`: independent checks, strongest source first | developer | reference | `docs/reference/modules.md` | move |
| `docs/architecture.md` | 6. `viz/`: figures | developer | explanation | see the rows below | split |
| `docs/architecture.md` | ↳ the reasons and contracts | developer | explanation | `docs/explanation/architecture.md` | move |
| `docs/architecture.md` | ↳ the module, function and test lists | developer | reference | `docs/reference/modules.md` | move |
| `docs/architecture.md` | 7. `app/`: Streamlit | developer | reference | see the rows below | split |
| `docs/architecture.md` | ↳ module and page lists | developer | reference | `docs/reference/modules.md` | move |
| `docs/architecture.md` | ↳ the reasons and contracts | developer | explanation | `docs/explanation/architecture.md` | move |
| `docs/architecture.md` | ↳ import edges of `app/` (tests/test_architecture.py reads this sentence) | developer | explanation | `docs/explanation/architecture.md` | move |
| `docs/architecture.md` | ↳ The Gantt "Ask" field: talking to the schedule without a model reading it | planner, developer | explanation | `docs/explanation/ask-field.md` | move |
| `docs/architecture.md` | 8. `cli.py` | developer | reference | `docs/reference/modules.md` | move |
| `docs/architecture.md` | 9. Tests (`tests/`) | developer | reference | `docs/reference/modules.md` | move |
| `docs/architecture.md` | 10. Decisions | developer | explanation | `docs/adr/README.md` | link: docs/adr/README.md holds the records and their index |

### docs/codemap.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/codemap.md` | (generated: whole file) | developer | reference | `docs/reference/codemap.md` | move |

### docs/adr/README.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/README.md` | (introduction) | developer | explanation | `docs/adr/README.md` | keep |
| `docs/adr/README.md` | Format | developer | explanation | `docs/adr/README.md` | keep |
| `docs/adr/README.md` | Index | developer | explanation | `docs/adr/README.md` | keep |
| `docs/adr/README.md` | Pending | developer | explanation | `docs/adr/README.md` | keep |

### docs/refactor-front-plan.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/refactor-front-plan.md` | (introduction) | developer | record | `docs/archive/2026-11-19-front-refactoring-plan.md` | archive |
| `docs/refactor-front-plan.md` | Status against the code | developer | record | `docs/archive/2026-11-19-front-refactoring-plan.md` | archive |
| `docs/refactor-front-plan.md` | 1. Scope and method | developer | record | `docs/archive/2026-11-19-front-refactoring-plan.md` | archive |
| `docs/refactor-front-plan.md` | 2. Safety net first | developer | record | `docs/archive/2026-11-19-front-refactoring-plan.md` | archive |
| `docs/refactor-front-plan.md` | 2bis. Security review of the front | developer | record | `docs/archive/2026-11-19-front-refactoring-plan.md` | archive |
| `docs/refactor-front-plan.md` | 3. Work packages | developer | record | `docs/archive/2026-11-19-front-refactoring-plan.md` | archive |
| `docs/refactor-front-plan.md` | 4. Dependency order and invariants | developer | record | `docs/archive/2026-11-19-front-refactoring-plan.md` | archive |
| `docs/refactor-front-plan.md` | 5. Appendices | developer | record | `docs/archive/2026-11-19-front-refactoring-plan.md` | archive |
| `docs/refactor-front-plan.md` | 6. Open items framed for the maintainer | developer | record | `docs/archive/2026-11-19-front-refactoring-plan.md` | archive |
| `docs/refactor-front-plan.md` | Review of this plan | developer | record | `docs/archive/2026-11-19-front-refactoring-plan.md` | archive |

The files of `docs/refactor-front/` that are not Markdown (findings.json, review.json, no_exceptions.sh, time_pages.py, widgets-without-help.txt) go to `docs/archive/2026-11-19-front-refactoring/` with it.

### docs/refactor-front/executor-brief.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/refactor-front/executor-brief.md` | (introduction) | developer | record | `docs/archive/2026-11-19-front-refactoring/executor-brief.md` | archive |
| `docs/refactor-front/executor-brief.md` | Status against the code | developer | record | `docs/archive/2026-11-19-front-refactoring/executor-brief.md` | archive |
| `docs/refactor-front/executor-brief.md` | Read first | developer | record | `docs/archive/2026-11-19-front-refactoring/executor-brief.md` | archive |
| `docs/refactor-front/executor-brief.md` | Binding rules | developer | record | `docs/archive/2026-11-19-front-refactoring/executor-brief.md` | archive |
| `docs/refactor-front/executor-brief.md` | Method of the executor | developer | record | `docs/archive/2026-11-19-front-refactoring/executor-brief.md` | archive |
| `docs/refactor-front/executor-brief.md` | Full gate | developer | record | `docs/archive/2026-11-19-front-refactoring/executor-brief.md` | archive |
| `docs/refactor-front/executor-brief.md` | Method of the reviewer | developer | record | `docs/archive/2026-11-19-front-refactoring/executor-brief.md` | archive |

### docs/refactor-front/redesign-and-readings.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/refactor-front/redesign-and-readings.md` | (introduction) | developer | record | `docs/archive/2026-11-19-front-refactoring/redesign-and-readings.md` | archive |
| `docs/refactor-front/redesign-and-readings.md` | Status against the code | developer | record | `docs/archive/2026-11-19-front-refactoring/redesign-and-readings.md` | archive |
| `docs/refactor-front/redesign-and-readings.md` | A1. Redesign where two things do the same thing | developer | record | `docs/archive/2026-11-19-front-refactoring/redesign-and-readings.md` | archive |
| `docs/refactor-front/redesign-and-readings.md` | A2. Widgets without a help tooltip | developer | record | `docs/archive/2026-11-19-front-refactoring/redesign-and-readings.md` | archive |
| `docs/refactor-front/redesign-and-readings.md` | A3. "How to read this chart" for every figure and metric table | developer | record | `docs/archive/2026-11-19-front-refactoring/redesign-and-readings.md` | archive |

### docs/refactor-front/security-and-uncovered.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/refactor-front/security-and-uncovered.md` | (introduction) | developer | record | `docs/archive/2026-11-19-front-refactoring/security-and-uncovered.md` | archive |
| `docs/refactor-front/security-and-uncovered.md` | Status against the code | developer | record | `docs/archive/2026-11-19-front-refactoring/security-and-uncovered.md` | archive |
| `docs/refactor-front/security-and-uncovered.md` | B1. Security of the front | developer | record | `docs/archive/2026-11-19-front-refactoring/security-and-uncovered.md` | archive |
| `docs/refactor-front/security-and-uncovered.md` | B2. Files the six lenses never opened | developer | record | `docs/archive/2026-11-19-front-refactoring/security-and-uncovered.md` | archive |
| `docs/refactor-front/security-and-uncovered.md` | B3. Framing of the three open items (choice left to the maintainer) | developer | record | `docs/archive/2026-11-19-front-refactoring/security-and-uncovered.md` | archive |

### docs/quality-plan.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/quality-plan.md` | (introduction) | developer | record | `docs/archive/2026-11-22-quality-plan.md` | archive |
| `docs/quality-plan.md` | Q1 — Confirmed bugs (one PR each, S) | developer | record | `docs/archive/2026-11-22-quality-plan.md` | archive |
| `docs/quality-plan.md` | Q2 — Performance outside the engine (ordered by gain per line) | developer | record | `docs/archive/2026-11-22-quality-plan.md` | archive |
| `docs/quality-plan.md` | Q3 — Structure (byte-identical moves, in this order) | developer | record | `docs/archive/2026-11-22-quality-plan.md` | archive |
| `docs/quality-plan.md` | Q4 — Messages (P18, `docs/refactor-front-plan.md` P18 and appendix H) | developer | record | `docs/archive/2026-11-22-quality-plan.md` | archive |
| `docs/quality-plan.md` | Q5 — Demo and tests that see the features (TOOLS-07, L) | developer | record | `docs/archive/2026-11-22-quality-plan.md` | archive |
| `docs/quality-plan.md` | Documentation and tests (tests session, tracks A and B) | developer | record | `docs/archive/2026-11-22-quality-plan.md` | archive |

### docs/structure-proposal.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/structure-proposal.md` | (introduction) | developer | record | `docs/archive/2026-11-24-structure-proposal.md` | archive |
| `docs/structure-proposal.md` | Problem | developer | record | `docs/archive/2026-11-24-structure-proposal.md` | archive |
| `docs/structure-proposal.md` | Options | developer | record | `docs/archive/2026-11-24-structure-proposal.md` | archive |
| `docs/structure-proposal.md` | Proposed choice: option B | developer | record | `docs/archive/2026-11-24-structure-proposal.md` | archive |
| `docs/structure-proposal.md` | Verification (each PR) | developer | record | `docs/archive/2026-11-24-structure-proposal.md` | archive |
| `docs/structure-proposal.md` | 1. Target tree | developer | record | `docs/archive/2026-11-24-structure-proposal.md` | archive |
| `docs/structure-proposal.md` | 2. Files to split | developer | record | `docs/archive/2026-11-24-structure-proposal.md` | archive |
| `docs/structure-proposal.md` | 3. What does not move, and why | developer | record | `docs/archive/2026-11-24-structure-proposal.md` | archive |
| `docs/structure-proposal.md` | 4. Move constraints and risks | developer | record | `docs/archive/2026-11-24-structure-proposal.md` | archive |
| `docs/structure-proposal.md` | 5. Ordered PR plan | developer | record | `docs/archive/2026-11-24-structure-proposal.md` | archive |
| `docs/structure-proposal.md` | 6. Open questions for the maintainer | developer | record | `docs/archive/2026-11-24-structure-proposal.md` | archive |
| `docs/structure-proposal.md` | Review corrections | developer | record | `docs/archive/2026-11-24-structure-proposal.md` | archive |

### docs/rewrite-study.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/rewrite-study.md` | (introduction) | developer | record | `docs/archive/2026-12-14-rewrite-study.md` | archive |
| `docs/rewrite-study.md` | 1. Problem | developer | record | `docs/archive/2026-12-14-rewrite-study.md` | archive |
| `docs/rewrite-study.md` | 2. Requirements | developer | record | `docs/archive/2026-12-14-rewrite-study.md` | archive |
| `docs/rewrite-study.md` | 3. Options | developer | record | `docs/archive/2026-12-14-rewrite-study.md` | archive |
| `docs/rewrite-study.md` | 4. Security and privacy | developer | record | `docs/archive/2026-12-14-rewrite-study.md` | archive |
| `docs/rewrite-study.md` | 5. Choice | developer | record | `docs/archive/2026-12-14-rewrite-study.md` | archive |
| `docs/rewrite-study.md` | 6. Verification | developer | record | `docs/archive/2026-12-14-rewrite-study.md` | archive |
| `docs/rewrite-study.md` | 7. Pull requests | developer | record | `docs/archive/2026-12-14-rewrite-study.md` | archive |
| `docs/rewrite-study.md` | 8. What stays intact | developer | record | `docs/archive/2026-12-14-rewrite-study.md` | archive |
| `docs/rewrite-study.md` | 9. Open questions for the maintainer (2026-12-14) | developer | record | `docs/archive/2026-12-14-rewrite-study.md` | archive |

### CHANGELOG.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `CHANGELOG.md` | (introduction) | IT, developer | record | `CHANGELOG.md` | keep |
| `CHANGELOG.md` | [Unreleased] | IT, developer | record | `CHANGELOG.md` | keep |
| `CHANGELOG.md` | [1.0.0-rc.1] - not tagged yet | IT, developer | record | `CHANGELOG.md` | keep |
| `CHANGELOG.md` | [0.1.0] - never tagged | IT, developer | record | `CHANGELOG.md` | keep |

### docs/adr/0001-layered-architecture-one-way-data-flow.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0001-layered-architecture-one-way-data-flow.md` | (introduction) | developer | explanation | `docs/adr/0001-layered-architecture-one-way-data-flow.md` | keep |
| `docs/adr/0001-layered-architecture-one-way-data-flow.md` | Context | developer | explanation | `docs/adr/0001-layered-architecture-one-way-data-flow.md` | keep |
| `docs/adr/0001-layered-architecture-one-way-data-flow.md` | Options considered | developer | explanation | `docs/adr/0001-layered-architecture-one-way-data-flow.md` | keep |
| `docs/adr/0001-layered-architecture-one-way-data-flow.md` | Decision | developer | explanation | `docs/adr/0001-layered-architecture-one-way-data-flow.md` | keep |
| `docs/adr/0001-layered-architecture-one-way-data-flow.md` | Consequences | developer | explanation | `docs/adr/0001-layered-architecture-one-way-data-flow.md` | keep |
| `docs/adr/0001-layered-architecture-one-way-data-flow.md` | Verification | developer | explanation | `docs/adr/0001-layered-architecture-one-way-data-flow.md` | keep |
| `docs/adr/0001-layered-architecture-one-way-data-flow.md` | References | developer | explanation | `docs/adr/0001-layered-architecture-one-way-data-flow.md` | keep |

### docs/adr/0002-format-parser-then-p6-model-with-load-contract.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | (introduction) | developer | explanation | `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | keep |
| `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | Context | developer | explanation | `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | keep |
| `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | Options considered | developer | explanation | `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | keep |
| `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | Decision | developer | explanation | `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | keep |
| `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | Consequences | developer | explanation | `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | keep |
| `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | Verification | developer | explanation | `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | keep |
| `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | References | developer | explanation | `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | keep |

### docs/adr/0003-activity-identity-by-task-code.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0003-activity-identity-by-task-code.md` | (introduction) | developer | explanation | `docs/adr/0003-activity-identity-by-task-code.md` | keep |
| `docs/adr/0003-activity-identity-by-task-code.md` | Context | developer | explanation | `docs/adr/0003-activity-identity-by-task-code.md` | keep |
| `docs/adr/0003-activity-identity-by-task-code.md` | Options considered | developer | explanation | `docs/adr/0003-activity-identity-by-task-code.md` | keep |
| `docs/adr/0003-activity-identity-by-task-code.md` | Decision | developer | explanation | `docs/adr/0003-activity-identity-by-task-code.md` | keep |
| `docs/adr/0003-activity-identity-by-task-code.md` | Consequences | developer | explanation | `docs/adr/0003-activity-identity-by-task-code.md` | keep |
| `docs/adr/0003-activity-identity-by-task-code.md` | Verification | developer | explanation | `docs/adr/0003-activity-identity-by-task-code.md` | keep |
| `docs/adr/0003-activity-identity-by-task-code.md` | References | developer | explanation | `docs/adr/0003-activity-identity-by-task-code.md` | keep |

### docs/adr/0004-hours-stored-working-days-on-activity-calendar.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | (introduction) | developer | explanation | `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | keep |
| `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | Context | developer | explanation | `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | keep |
| `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | Options considered | developer | explanation | `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | keep |
| `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | Decision | developer | explanation | `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | keep |
| `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | Consequences | developer | explanation | `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | keep |
| `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | Verification | developer | explanation | `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | keep |
| `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | References | developer | explanation | `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | keep |

### docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | (introduction) | developer | explanation | `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | keep |
| `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | Context | developer | explanation | `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | keep |
| `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | Options considered | developer | explanation | `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | keep |
| `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | Decision | developer | explanation | `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | keep |
| `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | Consequences | developer | explanation | `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | keep |
| `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | Verification | developer | explanation | `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | keep |
| `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | References | developer | explanation | `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | keep |

### docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | (introduction) | developer | explanation | `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | keep |
| `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | Context | developer | explanation | `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | keep |
| `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | Options considered | developer | explanation | `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | keep |
| `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | Decision | developer | explanation | `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | keep |
| `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | Consequences | developer | explanation | `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | keep |
| `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | Verification | developer | explanation | `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | keep |
| `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | References | developer | explanation | `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | keep |

### docs/adr/0007-own-cpm-engine-validated-against-p6.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | (introduction) | developer | explanation | `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | keep |
| `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | Context | developer | explanation | `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | keep |
| `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | Options considered | developer | explanation | `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | keep |
| `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | Decision | developer | explanation | `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | keep |
| `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | Consequences | developer | explanation | `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | keep |
| `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | Verification | developer | explanation | `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | keep |
| `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | References | developer | explanation | `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | keep |

### docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | (introduction) | developer | explanation | `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | keep |
| `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | Context | developer | explanation | `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | keep |
| `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | Options considered | developer | explanation | `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | keep |
| `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | Decision | developer | explanation | `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | keep |
| `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | Consequences | developer | explanation | `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | keep |
| `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | Verification | developer | explanation | `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | keep |
| `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | References | developer | explanation | `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | keep |

### docs/adr/0009-standards-as-toml-one-function-per-check.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0009-standards-as-toml-one-function-per-check.md` | (introduction) | developer | explanation | `docs/adr/0009-standards-as-toml-one-function-per-check.md` | keep |
| `docs/adr/0009-standards-as-toml-one-function-per-check.md` | Context | developer | explanation | `docs/adr/0009-standards-as-toml-one-function-per-check.md` | keep |
| `docs/adr/0009-standards-as-toml-one-function-per-check.md` | Options considered | developer | explanation | `docs/adr/0009-standards-as-toml-one-function-per-check.md` | keep |
| `docs/adr/0009-standards-as-toml-one-function-per-check.md` | Decision | developer | explanation | `docs/adr/0009-standards-as-toml-one-function-per-check.md` | keep |
| `docs/adr/0009-standards-as-toml-one-function-per-check.md` | Consequences | developer | explanation | `docs/adr/0009-standards-as-toml-one-function-per-check.md` | keep |
| `docs/adr/0009-standards-as-toml-one-function-per-check.md` | Verification | developer | explanation | `docs/adr/0009-standards-as-toml-one-function-per-check.md` | keep |
| `docs/adr/0009-standards-as-toml-one-function-per-check.md` | References | developer | explanation | `docs/adr/0009-standards-as-toml-one-function-per-check.md` | keep |

### docs/adr/0010-traced-numbers-named-populations-and-explanations.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | (introduction) | developer | explanation | `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | keep |
| `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | Context | developer | explanation | `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | keep |
| `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | Options considered | developer | explanation | `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | keep |
| `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | Decision | developer | explanation | `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | keep |
| `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | Consequences | developer | explanation | `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | keep |
| `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | Verification | developer | explanation | `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | keep |
| `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | References | developer | explanation | `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | keep |

### docs/adr/0011-golden-characterization-tests.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0011-golden-characterization-tests.md` | (introduction) | developer | explanation | `docs/adr/0011-golden-characterization-tests.md` | keep |
| `docs/adr/0011-golden-characterization-tests.md` | Context | developer | explanation | `docs/adr/0011-golden-characterization-tests.md` | keep |
| `docs/adr/0011-golden-characterization-tests.md` | Options considered | developer | explanation | `docs/adr/0011-golden-characterization-tests.md` | keep |
| `docs/adr/0011-golden-characterization-tests.md` | Decision | developer | explanation | `docs/adr/0011-golden-characterization-tests.md` | keep |
| `docs/adr/0011-golden-characterization-tests.md` | Consequences | developer | explanation | `docs/adr/0011-golden-characterization-tests.md` | keep |
| `docs/adr/0011-golden-characterization-tests.md` | Verification | developer | explanation | `docs/adr/0011-golden-characterization-tests.md` | keep |
| `docs/adr/0011-golden-characterization-tests.md` | References | developer | explanation | `docs/adr/0011-golden-characterization-tests.md` | keep |

### docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | (introduction) | developer | explanation | `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | keep |
| `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | Context | developer | explanation | `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | keep |
| `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | Options considered | developer | explanation | `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | keep |
| `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | Decision | developer | explanation | `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | keep |
| `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | Consequences | developer | explanation | `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | keep |
| `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | Verification | developer | explanation | `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | keep |
| `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | References | developer | explanation | `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | keep |

### docs/adr/0013-mutation-testing-weekly-baseline.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0013-mutation-testing-weekly-baseline.md` | (introduction) | developer | explanation | `docs/adr/0013-mutation-testing-weekly-baseline.md` | keep |
| `docs/adr/0013-mutation-testing-weekly-baseline.md` | Context | developer | explanation | `docs/adr/0013-mutation-testing-weekly-baseline.md` | keep |
| `docs/adr/0013-mutation-testing-weekly-baseline.md` | Options considered | developer | explanation | `docs/adr/0013-mutation-testing-weekly-baseline.md` | keep |
| `docs/adr/0013-mutation-testing-weekly-baseline.md` | Decision | developer | explanation | `docs/adr/0013-mutation-testing-weekly-baseline.md` | keep |
| `docs/adr/0013-mutation-testing-weekly-baseline.md` | Consequences | developer | explanation | `docs/adr/0013-mutation-testing-weekly-baseline.md` | keep |
| `docs/adr/0013-mutation-testing-weekly-baseline.md` | Verification | developer | explanation | `docs/adr/0013-mutation-testing-weekly-baseline.md` | keep |
| `docs/adr/0013-mutation-testing-weekly-baseline.md` | References | developer | explanation | `docs/adr/0013-mutation-testing-weekly-baseline.md` | keep |

### docs/adr/0014-no-real-schedule-in-repository.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0014-no-real-schedule-in-repository.md` | (introduction) | developer | explanation | `docs/adr/0014-no-real-schedule-in-repository.md` | keep |
| `docs/adr/0014-no-real-schedule-in-repository.md` | Context | developer | explanation | `docs/adr/0014-no-real-schedule-in-repository.md` | keep |
| `docs/adr/0014-no-real-schedule-in-repository.md` | Options considered | developer | explanation | `docs/adr/0014-no-real-schedule-in-repository.md` | keep |
| `docs/adr/0014-no-real-schedule-in-repository.md` | Decision | developer | explanation | `docs/adr/0014-no-real-schedule-in-repository.md` | keep |
| `docs/adr/0014-no-real-schedule-in-repository.md` | Consequences | developer | explanation | `docs/adr/0014-no-real-schedule-in-repository.md` | keep |
| `docs/adr/0014-no-real-schedule-in-repository.md` | Verification | developer | explanation | `docs/adr/0014-no-real-schedule-in-repository.md` | keep |
| `docs/adr/0014-no-real-schedule-in-repository.md` | References | developer | explanation | `docs/adr/0014-no-real-schedule-in-repository.md` | keep |

### docs/adr/0015-anonymised-downloads-by-default.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0015-anonymised-downloads-by-default.md` | (introduction) | developer | explanation | `docs/adr/0015-anonymised-downloads-by-default.md` | keep |
| `docs/adr/0015-anonymised-downloads-by-default.md` | Context | developer | explanation | `docs/adr/0015-anonymised-downloads-by-default.md` | keep |
| `docs/adr/0015-anonymised-downloads-by-default.md` | Options considered | developer | explanation | `docs/adr/0015-anonymised-downloads-by-default.md` | keep |
| `docs/adr/0015-anonymised-downloads-by-default.md` | Decision | developer | explanation | `docs/adr/0015-anonymised-downloads-by-default.md` | keep |
| `docs/adr/0015-anonymised-downloads-by-default.md` | Consequences | developer | explanation | `docs/adr/0015-anonymised-downloads-by-default.md` | keep |
| `docs/adr/0015-anonymised-downloads-by-default.md` | Verification | developer | explanation | `docs/adr/0015-anonymised-downloads-by-default.md` | keep |
| `docs/adr/0015-anonymised-downloads-by-default.md` | References | developer | explanation | `docs/adr/0015-anonymised-downloads-by-default.md` | keep |

### docs/adr/0016-streamlit-web-app-pages-compose-analyses.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | (introduction) | developer | explanation | `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | keep |
| `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | Context | developer | explanation | `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | keep |
| `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | Options considered | developer | explanation | `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | keep |
| `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | Decision | developer | explanation | `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | keep |
| `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | Consequences | developer | explanation | `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | keep |
| `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | Verification | developer | explanation | `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | keep |
| `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | References | developer | explanation | `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | keep |

### docs/adr/0017-background-loading-worker-processes-and-session-memo.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | (introduction) | developer | explanation | `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | keep |
| `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | Context | developer | explanation | `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | keep |
| `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | Options considered | developer | explanation | `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | keep |
| `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | Decision | developer | explanation | `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | keep |
| `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | Consequences | developer | explanation | `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | keep |
| `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | Verification | developer | explanation | `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | keep |
| `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | References | developer | explanation | `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | keep |

### docs/adr/0018-baseline-read-per-page-with-kind-and-source.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | (introduction) | developer | explanation | `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | keep |
| `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | Context | developer | explanation | `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | keep |
| `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | Options considered | developer | explanation | `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | keep |
| `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | Decision | developer | explanation | `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | keep |
| `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | Consequences | developer | explanation | `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | keep |
| `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | Verification | developer | explanation | `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | keep |
| `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | References | developer | explanation | `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | keep |

### docs/adr/0019-p6-xml-export-for-baselines.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0019-p6-xml-export-for-baselines.md` | (introduction) | developer | explanation | `docs/adr/0019-p6-xml-export-for-baselines.md` | keep |
| `docs/adr/0019-p6-xml-export-for-baselines.md` | Context | developer | explanation | `docs/adr/0019-p6-xml-export-for-baselines.md` | keep |
| `docs/adr/0019-p6-xml-export-for-baselines.md` | Options considered | developer | explanation | `docs/adr/0019-p6-xml-export-for-baselines.md` | keep |
| `docs/adr/0019-p6-xml-export-for-baselines.md` | Decision | developer | explanation | `docs/adr/0019-p6-xml-export-for-baselines.md` | keep |
| `docs/adr/0019-p6-xml-export-for-baselines.md` | Consequences | developer | explanation | `docs/adr/0019-p6-xml-export-for-baselines.md` | keep |
| `docs/adr/0019-p6-xml-export-for-baselines.md` | Verification | developer | explanation | `docs/adr/0019-p6-xml-export-for-baselines.md` | keep |
| `docs/adr/0019-p6-xml-export-for-baselines.md` | References | developer | explanation | `docs/adr/0019-p6-xml-export-for-baselines.md` | keep |

### docs/adr/0020-ask-field-deterministic-grammar-no-llm.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | (introduction) | developer | explanation | `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | keep |
| `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | Context | developer | explanation | `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | keep |
| `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | Options considered | developer | explanation | `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | keep |
| `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | Decision | developer | explanation | `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | keep |
| `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | Consequences | developer | explanation | `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | keep |
| `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | Verification | developer | explanation | `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | keep |
| `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | References | developer | explanation | `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | keep |

### docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | (introduction) | developer | explanation | `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | keep |
| `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | Context | developer | explanation | `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | keep |
| `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | Options considered | developer | explanation | `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | keep |
| `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | Decision | developer | explanation | `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | keep |
| `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | Consequences | developer | explanation | `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | keep |
| `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | Verification | developer | explanation | `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | keep |
| `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | References | developer | explanation | `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | keep |

### docs/adr/0022-power-bi-star-schema-export.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0022-power-bi-star-schema-export.md` | (introduction) | developer | explanation | `docs/adr/0022-power-bi-star-schema-export.md` | keep |
| `docs/adr/0022-power-bi-star-schema-export.md` | Context | developer | explanation | `docs/adr/0022-power-bi-star-schema-export.md` | keep |
| `docs/adr/0022-power-bi-star-schema-export.md` | Options considered | developer | explanation | `docs/adr/0022-power-bi-star-schema-export.md` | keep |
| `docs/adr/0022-power-bi-star-schema-export.md` | Decision | developer | explanation | `docs/adr/0022-power-bi-star-schema-export.md` | keep |
| `docs/adr/0022-power-bi-star-schema-export.md` | Consequences | developer | explanation | `docs/adr/0022-power-bi-star-schema-export.md` | keep |
| `docs/adr/0022-power-bi-star-schema-export.md` | Verification | developer | explanation | `docs/adr/0022-power-bi-star-schema-export.md` | keep |
| `docs/adr/0022-power-bi-star-schema-export.md` | References | developer | explanation | `docs/adr/0022-power-bi-star-schema-export.md` | keep |

### docs/adr/0023-csv-formula-injection-neutralised.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0023-csv-formula-injection-neutralised.md` | (introduction) | developer | explanation | `docs/adr/0023-csv-formula-injection-neutralised.md` | keep |
| `docs/adr/0023-csv-formula-injection-neutralised.md` | Context | developer | explanation | `docs/adr/0023-csv-formula-injection-neutralised.md` | keep |
| `docs/adr/0023-csv-formula-injection-neutralised.md` | Options considered | developer | explanation | `docs/adr/0023-csv-formula-injection-neutralised.md` | keep |
| `docs/adr/0023-csv-formula-injection-neutralised.md` | Decision | developer | explanation | `docs/adr/0023-csv-formula-injection-neutralised.md` | keep |
| `docs/adr/0023-csv-formula-injection-neutralised.md` | Consequences | developer | explanation | `docs/adr/0023-csv-formula-injection-neutralised.md` | keep |
| `docs/adr/0023-csv-formula-injection-neutralised.md` | Verification | developer | explanation | `docs/adr/0023-csv-formula-injection-neutralised.md` | keep |
| `docs/adr/0023-csv-formula-injection-neutralised.md` | References | developer | explanation | `docs/adr/0023-csv-formula-injection-neutralised.md` | keep |

### docs/adr/0024-local-first-hardened-container.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0024-local-first-hardened-container.md` | (introduction) | developer | explanation | `docs/adr/0024-local-first-hardened-container.md` | keep |
| `docs/adr/0024-local-first-hardened-container.md` | Context | developer | explanation | `docs/adr/0024-local-first-hardened-container.md` | keep |
| `docs/adr/0024-local-first-hardened-container.md` | Options considered | developer | explanation | `docs/adr/0024-local-first-hardened-container.md` | keep |
| `docs/adr/0024-local-first-hardened-container.md` | Decision | developer | explanation | `docs/adr/0024-local-first-hardened-container.md` | keep |
| `docs/adr/0024-local-first-hardened-container.md` | Consequences | developer | explanation | `docs/adr/0024-local-first-hardened-container.md` | keep |
| `docs/adr/0024-local-first-hardened-container.md` | Verification | developer | explanation | `docs/adr/0024-local-first-hardened-container.md` | keep |
| `docs/adr/0024-local-first-hardened-container.md` | References | developer | explanation | `docs/adr/0024-local-first-hardened-container.md` | keep |

### docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | (introduction) | developer | explanation | `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | keep |
| `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | Context | developer | explanation | `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | keep |
| `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | Options considered | developer | explanation | `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | keep |
| `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | Decision | developer | explanation | `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | keep |
| `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | Consequences | developer | explanation | `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | keep |
| `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | Verification | developer | explanation | `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | keep |
| `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | References | developer | explanation | `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | keep |

### docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | (introduction) | developer | explanation | `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | keep |
| `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | Context | developer | explanation | `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | keep |
| `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | Options considered | developer | explanation | `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | keep |
| `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | Decision | developer | explanation | `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | keep |
| `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | Consequences | developer | explanation | `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | keep |
| `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | Verification | developer | explanation | `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | keep |
| `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | References | developer | explanation | `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | keep |

### docs/adr/0027-publish-only-tested-commits-with-provenance.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | (introduction) | developer | explanation | `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | keep |
| `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | Context | developer | explanation | `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | keep |
| `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | Options considered | developer | explanation | `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | keep |
| `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | Decision | developer | explanation | `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | keep |
| `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | Consequences | developer | explanation | `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | keep |
| `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | Verification | developer | explanation | `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | keep |
| `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | References | developer | explanation | `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | keep |

### docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | (introduction) | developer | explanation | `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | keep |
| `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | Context | developer | explanation | `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | keep |
| `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | Options considered | developer | explanation | `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | keep |
| `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | Decision | developer | explanation | `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | keep |
| `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | Consequences | developer | explanation | `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | keep |
| `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | Verification | developer | explanation | `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | keep |
| `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | References | developer | explanation | `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | keep |

### docs/adr/0029-typed-folder-read-under-one-root.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0029-typed-folder-read-under-one-root.md` | (introduction) | developer | explanation | `docs/adr/0029-typed-folder-read-under-one-root.md` | keep |
| `docs/adr/0029-typed-folder-read-under-one-root.md` | Context | developer | explanation | `docs/adr/0029-typed-folder-read-under-one-root.md` | keep |
| `docs/adr/0029-typed-folder-read-under-one-root.md` | Options considered | developer | explanation | `docs/adr/0029-typed-folder-read-under-one-root.md` | keep |
| `docs/adr/0029-typed-folder-read-under-one-root.md` | Decision | developer | explanation | `docs/adr/0029-typed-folder-read-under-one-root.md` | keep |
| `docs/adr/0029-typed-folder-read-under-one-root.md` | Consequences | developer | explanation | `docs/adr/0029-typed-folder-read-under-one-root.md` | keep |
| `docs/adr/0029-typed-folder-read-under-one-root.md` | Verification | developer | explanation | `docs/adr/0029-typed-folder-read-under-one-root.md` | keep |
| `docs/adr/0029-typed-folder-read-under-one-root.md` | References | developer | explanation | `docs/adr/0029-typed-folder-read-under-one-root.md` | keep |

### docs/adr/0030-accessible-self-contained-ui.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0030-accessible-self-contained-ui.md` | (introduction) | developer | explanation | `docs/adr/0030-accessible-self-contained-ui.md` | keep |
| `docs/adr/0030-accessible-self-contained-ui.md` | Context | developer | explanation | `docs/adr/0030-accessible-self-contained-ui.md` | keep |
| `docs/adr/0030-accessible-self-contained-ui.md` | Options considered | developer | explanation | `docs/adr/0030-accessible-self-contained-ui.md` | keep |
| `docs/adr/0030-accessible-self-contained-ui.md` | Decision | developer | explanation | `docs/adr/0030-accessible-self-contained-ui.md` | keep |
| `docs/adr/0030-accessible-self-contained-ui.md` | Consequences | developer | explanation | `docs/adr/0030-accessible-self-contained-ui.md` | keep |
| `docs/adr/0030-accessible-self-contained-ui.md` | Verification | developer | explanation | `docs/adr/0030-accessible-self-contained-ui.md` | keep |
| `docs/adr/0030-accessible-self-contained-ui.md` | References | developer | explanation | `docs/adr/0030-accessible-self-contained-ui.md` | keep |

### docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | (introduction) | developer | explanation | `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | keep |
| `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | Context | developer | explanation | `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | keep |
| `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | Options considered | developer | explanation | `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | keep |
| `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | Decision | developer | explanation | `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | keep |
| `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | Consequences | developer | explanation | `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | keep |
| `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | Verification | developer | explanation | `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | keep |
| `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | Evidence for the behaviours this record relies on | developer | explanation | `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | keep |
| `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | The app verifies the ID token (2026-12-24) | developer | explanation | `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | keep |
| `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | Gaps after this record (ASVS 5.0.0, Level 2) | developer | explanation | `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | keep |
| `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | References | developer | explanation | `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | keep |
| `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | oauth2-proxy and a copied cookie (2026-12-24) | developer | explanation | `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | keep |
| `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | Pocket ID's session ends at the redirect (2026-12-24) | developer | explanation | `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | keep |

### docs/adr/0032-archive-with-project-key-and-movement-journal.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | (introduction) | developer | explanation | `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | keep |
| `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | Context | developer | explanation | `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | keep |
| `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | Options considered | developer | explanation | `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | keep |
| `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | Decision | developer | explanation | `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | keep |
| `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | Consequences | developer | explanation | `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | keep |
| `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | Verification | developer | explanation | `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | keep |
| `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | References | developer | explanation | `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | keep |

### docs/adr/0033-slip-by-activity-code.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0033-slip-by-activity-code.md` | (introduction) | developer | explanation | `docs/adr/0033-slip-by-activity-code.md` | keep |
| `docs/adr/0033-slip-by-activity-code.md` | Context | developer | explanation | `docs/adr/0033-slip-by-activity-code.md` | keep |
| `docs/adr/0033-slip-by-activity-code.md` | Options considered | developer | explanation | `docs/adr/0033-slip-by-activity-code.md` | keep |
| `docs/adr/0033-slip-by-activity-code.md` | Decision | developer | explanation | `docs/adr/0033-slip-by-activity-code.md` | keep |
| `docs/adr/0033-slip-by-activity-code.md` | Consequences | developer | explanation | `docs/adr/0033-slip-by-activity-code.md` | keep |
| `docs/adr/0033-slip-by-activity-code.md` | Verification | developer | explanation | `docs/adr/0033-slip-by-activity-code.md` | keep |
| `docs/adr/0033-slip-by-activity-code.md` | References | developer | explanation | `docs/adr/0033-slip-by-activity-code.md` | keep |

### docs/adr/0034-report-as-layout-plus-figures.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0034-report-as-layout-plus-figures.md` | (introduction) | developer | explanation | `docs/adr/0034-report-as-layout-plus-figures.md` | keep |
| `docs/adr/0034-report-as-layout-plus-figures.md` | Context | developer | explanation | `docs/adr/0034-report-as-layout-plus-figures.md` | keep |
| `docs/adr/0034-report-as-layout-plus-figures.md` | Options considered | developer | explanation | `docs/adr/0034-report-as-layout-plus-figures.md` | keep |
| `docs/adr/0034-report-as-layout-plus-figures.md` | Decision | developer | explanation | `docs/adr/0034-report-as-layout-plus-figures.md` | keep |
| `docs/adr/0034-report-as-layout-plus-figures.md` | Consequences | developer | explanation | `docs/adr/0034-report-as-layout-plus-figures.md` | keep |
| `docs/adr/0034-report-as-layout-plus-figures.md` | Verification | developer | explanation | `docs/adr/0034-report-as-layout-plus-figures.md` | keep |

### docs/adr/0035-dalux-exports-read-from-files-with-calamine.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | (introduction) | developer | explanation | `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | keep |
| `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | Context | developer | explanation | `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | keep |
| `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | Options considered | developer | explanation | `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | keep |
| `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | Decision | developer | explanation | `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | keep |
| `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | Consequences | developer | explanation | `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | keep |
| `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | Verification | developer | explanation | `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | keep |
| `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | References | developer | explanation | `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | keep |

### docs/adr/0036-dalux-items-linked-by-room-and-lot-codes.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0036-dalux-items-linked-by-room-and-lot-codes.md` | (introduction) | developer | explanation | `docs/adr/0036-dalux-items-linked-by-room-and-lot-codes.md` | keep |
| `docs/adr/0036-dalux-items-linked-by-room-and-lot-codes.md` | Context | developer | explanation | `docs/adr/0036-dalux-items-linked-by-room-and-lot-codes.md` | keep |
| `docs/adr/0036-dalux-items-linked-by-room-and-lot-codes.md` | Options considered | developer | explanation | `docs/adr/0036-dalux-items-linked-by-room-and-lot-codes.md` | keep |
| `docs/adr/0036-dalux-items-linked-by-room-and-lot-codes.md` | Decision | developer | explanation | `docs/adr/0036-dalux-items-linked-by-room-and-lot-codes.md` | keep |
| `docs/adr/0036-dalux-items-linked-by-room-and-lot-codes.md` | Consequences | developer | explanation | `docs/adr/0036-dalux-items-linked-by-room-and-lot-codes.md` | keep |

### docs/adr/0037-dalux-alerts-on-the-latest-update-only.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0037-dalux-alerts-on-the-latest-update-only.md` | (introduction) | developer | explanation | `docs/adr/0037-dalux-alerts-on-the-latest-update-only.md` | keep |
| `docs/adr/0037-dalux-alerts-on-the-latest-update-only.md` | Context | developer | explanation | `docs/adr/0037-dalux-alerts-on-the-latest-update-only.md` | keep |
| `docs/adr/0037-dalux-alerts-on-the-latest-update-only.md` | Decision | developer | explanation | `docs/adr/0037-dalux-alerts-on-the-latest-update-only.md` | keep |
| `docs/adr/0037-dalux-alerts-on-the-latest-update-only.md` | Options considered | developer | explanation | `docs/adr/0037-dalux-alerts-on-the-latest-update-only.md` | keep |
| `docs/adr/0037-dalux-alerts-on-the-latest-update-only.md` | Consequences | developer | explanation | `docs/adr/0037-dalux-alerts-on-the-latest-update-only.md` | keep |

### docs/adr/0038-full-page-as-a-native-dialog-shared-script-parts.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0038-full-page-as-a-native-dialog-shared-script-parts.md` | (introduction) | developer | explanation | `docs/adr/0038-full-page-as-a-native-dialog-shared-script-parts.md` | keep |
| `docs/adr/0038-full-page-as-a-native-dialog-shared-script-parts.md` | Context | developer | explanation | `docs/adr/0038-full-page-as-a-native-dialog-shared-script-parts.md` | keep |
| `docs/adr/0038-full-page-as-a-native-dialog-shared-script-parts.md` | Decision | developer | explanation | `docs/adr/0038-full-page-as-a-native-dialog-shared-script-parts.md` | keep |
| `docs/adr/0038-full-page-as-a-native-dialog-shared-script-parts.md` | Options considered | developer | explanation | `docs/adr/0038-full-page-as-a-native-dialog-shared-script-parts.md` | keep |
| `docs/adr/0038-full-page-as-a-native-dialog-shared-script-parts.md` | Consequences | developer | explanation | `docs/adr/0038-full-page-as-a-native-dialog-shared-script-parts.md` | keep |

### docs/adr/0039-each-update-on-its-own-baseline.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0039-each-update-on-its-own-baseline.md` | (introduction) | developer | explanation | `docs/adr/0039-each-update-on-its-own-baseline.md` | keep |
| `docs/adr/0039-each-update-on-its-own-baseline.md` | Context | developer | explanation | `docs/adr/0039-each-update-on-its-own-baseline.md` | keep |
| `docs/adr/0039-each-update-on-its-own-baseline.md` | Options considered | developer | explanation | `docs/adr/0039-each-update-on-its-own-baseline.md` | keep |
| `docs/adr/0039-each-update-on-its-own-baseline.md` | Decision | developer | explanation | `docs/adr/0039-each-update-on-its-own-baseline.md` | keep |
| `docs/adr/0039-each-update-on-its-own-baseline.md` | Consequences | developer | explanation | `docs/adr/0039-each-update-on-its-own-baseline.md` | keep |
| `docs/adr/0039-each-update-on-its-own-baseline.md` | Verification | developer | explanation | `docs/adr/0039-each-update-on-its-own-baseline.md` | keep |

### docs/adr/0040-one-menu-of-six-sections-in-the-sidebar.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0040-one-menu-of-six-sections-in-the-sidebar.md` | (introduction) | developer | explanation | `docs/adr/0040-one-menu-of-six-sections-in-the-sidebar.md` | keep |
| `docs/adr/0040-one-menu-of-six-sections-in-the-sidebar.md` | Context | developer | explanation | `docs/adr/0040-one-menu-of-six-sections-in-the-sidebar.md` | keep |
| `docs/adr/0040-one-menu-of-six-sections-in-the-sidebar.md` | Decision | developer | explanation | `docs/adr/0040-one-menu-of-six-sections-in-the-sidebar.md` | keep |
| `docs/adr/0040-one-menu-of-six-sections-in-the-sidebar.md` | Options considered | developer | explanation | `docs/adr/0040-one-menu-of-six-sections-in-the-sidebar.md` | keep |
| `docs/adr/0040-one-menu-of-six-sections-in-the-sidebar.md` | Consequences | developer | explanation | `docs/adr/0040-one-menu-of-six-sections-in-the-sidebar.md` | keep |
| `docs/adr/0040-one-menu-of-six-sections-in-the-sidebar.md` | Verification | developer | explanation | `docs/adr/0040-one-menu-of-six-sections-in-the-sidebar.md` | keep |

### docs/adr/0041-earned-schedule-min-max-on-p6-data.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | (introduction) | developer | explanation | `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | keep |
| `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | Context | developer | explanation | `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | keep |
| `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | Options considered | developer | explanation | `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | keep |
| `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | Decision | developer | explanation | `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | keep |
| `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | Verification | developer | explanation | `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | keep |
| `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | Consequences | developer | explanation | `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | keep |
| `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | References | developer | explanation | `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | keep |

### docs/adr/0042-ask-proposes-filters-the-reader-picks.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0042-ask-proposes-filters-the-reader-picks.md` | (introduction) | developer | explanation | `docs/adr/0042-ask-proposes-filters-the-reader-picks.md` | keep |
| `docs/adr/0042-ask-proposes-filters-the-reader-picks.md` | Context | developer | explanation | `docs/adr/0042-ask-proposes-filters-the-reader-picks.md` | keep |
| `docs/adr/0042-ask-proposes-filters-the-reader-picks.md` | Options considered | developer | explanation | `docs/adr/0042-ask-proposes-filters-the-reader-picks.md` | keep |
| `docs/adr/0042-ask-proposes-filters-the-reader-picks.md` | Decision | developer | explanation | `docs/adr/0042-ask-proposes-filters-the-reader-picks.md` | keep |
| `docs/adr/0042-ask-proposes-filters-the-reader-picks.md` | Consequences | developer | explanation | `docs/adr/0042-ask-proposes-filters-the-reader-picks.md` | keep |
| `docs/adr/0042-ask-proposes-filters-the-reader-picks.md` | Verification | developer | explanation | `docs/adr/0042-ask-proposes-filters-the-reader-picks.md` | keep |

### docs/adr/0043-page-texts-in-analysis-readings.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0043-page-texts-in-analysis-readings.md` | (introduction) | developer | explanation | `docs/adr/0043-page-texts-in-analysis-readings.md` | keep |
| `docs/adr/0043-page-texts-in-analysis-readings.md` | Context | developer | explanation | `docs/adr/0043-page-texts-in-analysis-readings.md` | keep |
| `docs/adr/0043-page-texts-in-analysis-readings.md` | Options considered | developer | explanation | `docs/adr/0043-page-texts-in-analysis-readings.md` | keep |
| `docs/adr/0043-page-texts-in-analysis-readings.md` | Decision | developer | explanation | `docs/adr/0043-page-texts-in-analysis-readings.md` | keep |
| `docs/adr/0043-page-texts-in-analysis-readings.md` | Verification | developer | explanation | `docs/adr/0043-page-texts-in-analysis-readings.md` | keep |
| `docs/adr/0043-page-texts-in-analysis-readings.md` | Consequences | developer | explanation | `docs/adr/0043-page-texts-in-analysis-readings.md` | keep |
| `docs/adr/0043-page-texts-in-analysis-readings.md` | References | developer | explanation | `docs/adr/0043-page-texts-in-analysis-readings.md` | keep |

### docs/adr/0044-card-help-and-section-captions-in-readings.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0044-card-help-and-section-captions-in-readings.md` | (introduction) | developer | explanation | `docs/adr/0044-card-help-and-section-captions-in-readings.md` | keep |
| `docs/adr/0044-card-help-and-section-captions-in-readings.md` | Context | developer | explanation | `docs/adr/0044-card-help-and-section-captions-in-readings.md` | keep |
| `docs/adr/0044-card-help-and-section-captions-in-readings.md` | Options considered | developer | explanation | `docs/adr/0044-card-help-and-section-captions-in-readings.md` | keep |
| `docs/adr/0044-card-help-and-section-captions-in-readings.md` | Decision | developer | explanation | `docs/adr/0044-card-help-and-section-captions-in-readings.md` | keep |
| `docs/adr/0044-card-help-and-section-captions-in-readings.md` | Verification | developer | explanation | `docs/adr/0044-card-help-and-section-captions-in-readings.md` | keep |
| `docs/adr/0044-card-help-and-section-captions-in-readings.md` | Consequences | developer | explanation | `docs/adr/0044-card-help-and-section-captions-in-readings.md` | keep |
| `docs/adr/0044-card-help-and-section-captions-in-readings.md` | References | developer | explanation | `docs/adr/0044-card-help-and-section-captions-in-readings.md` | keep |

### docs/adr/0045-logs-sent-to-a-second-machine.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0045-logs-sent-to-a-second-machine.md` | (introduction) | developer | explanation | `docs/adr/0045-logs-sent-to-a-second-machine.md` | keep |
| `docs/adr/0045-logs-sent-to-a-second-machine.md` | Context | developer | explanation | `docs/adr/0045-logs-sent-to-a-second-machine.md` | keep |
| `docs/adr/0045-logs-sent-to-a-second-machine.md` | Options considered | developer | explanation | `docs/adr/0045-logs-sent-to-a-second-machine.md` | keep |
| `docs/adr/0045-logs-sent-to-a-second-machine.md` | Decision | developer | explanation | `docs/adr/0045-logs-sent-to-a-second-machine.md` | keep |
| `docs/adr/0045-logs-sent-to-a-second-machine.md` | Privacy | developer | explanation | `docs/adr/0045-logs-sent-to-a-second-machine.md` | keep |
| `docs/adr/0045-logs-sent-to-a-second-machine.md` | Verification | developer | explanation | `docs/adr/0045-logs-sent-to-a-second-machine.md` | keep |
| `docs/adr/0045-logs-sent-to-a-second-machine.md` | Consequences | developer | explanation | `docs/adr/0045-logs-sent-to-a-second-machine.md` | keep |
| `docs/adr/0045-logs-sent-to-a-second-machine.md` | References | developer | explanation | `docs/adr/0045-logs-sent-to-a-second-machine.md` | keep |

### src/xerscope/sheets/P6/P6-01.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-01.md` | (introduction) | planner | reference | `src/xerscope/sheets/P6/P6-01.md` | keep |
| `src/xerscope/sheets/P6/P6-01.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-01.md` | keep |
| `src/xerscope/sheets/P6/P6-01.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-01.md` | keep |
| `src/xerscope/sheets/P6/P6-01.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-01.md` | keep |
| `src/xerscope/sheets/P6/P6-01.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-01.md` | keep |
| `src/xerscope/sheets/P6/P6-01.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-01.md` | keep |
| `src/xerscope/sheets/P6/P6-01.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-01.md` | keep |

### src/xerscope/sheets/P6/P6-02.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-02.md` | (introduction) | planner | reference | `src/xerscope/sheets/P6/P6-02.md` | keep |
| `src/xerscope/sheets/P6/P6-02.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-02.md` | keep |
| `src/xerscope/sheets/P6/P6-02.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-02.md` | keep |
| `src/xerscope/sheets/P6/P6-02.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-02.md` | keep |
| `src/xerscope/sheets/P6/P6-02.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-02.md` | keep |
| `src/xerscope/sheets/P6/P6-02.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-02.md` | keep |
| `src/xerscope/sheets/P6/P6-02.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-02.md` | keep |

### src/xerscope/sheets/P6/P6-03.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-03.md` | (introduction) | planner | reference | `src/xerscope/sheets/P6/P6-03.md` | keep |
| `src/xerscope/sheets/P6/P6-03.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-03.md` | keep |
| `src/xerscope/sheets/P6/P6-03.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-03.md` | keep |
| `src/xerscope/sheets/P6/P6-03.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-03.md` | keep |
| `src/xerscope/sheets/P6/P6-03.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-03.md` | keep |
| `src/xerscope/sheets/P6/P6-03.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-03.md` | keep |
| `src/xerscope/sheets/P6/P6-03.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-03.md` | keep |

### src/xerscope/sheets/P6/P6-04.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-04.md` | (introduction) | planner | reference | `src/xerscope/sheets/P6/P6-04.md` | keep |
| `src/xerscope/sheets/P6/P6-04.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-04.md` | keep |
| `src/xerscope/sheets/P6/P6-04.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-04.md` | keep |
| `src/xerscope/sheets/P6/P6-04.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-04.md` | keep |
| `src/xerscope/sheets/P6/P6-04.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-04.md` | keep |
| `src/xerscope/sheets/P6/P6-04.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-04.md` | keep |
| `src/xerscope/sheets/P6/P6-04.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-04.md` | keep |

### src/xerscope/sheets/P6/P6-05.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-05.md` | (introduction) | planner | reference | `src/xerscope/sheets/P6/P6-05.md` | keep |
| `src/xerscope/sheets/P6/P6-05.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-05.md` | keep |
| `src/xerscope/sheets/P6/P6-05.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-05.md` | keep |
| `src/xerscope/sheets/P6/P6-05.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-05.md` | keep |
| `src/xerscope/sheets/P6/P6-05.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-05.md` | keep |
| `src/xerscope/sheets/P6/P6-05.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-05.md` | keep |
| `src/xerscope/sheets/P6/P6-05.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-05.md` | keep |

### src/xerscope/sheets/P6/P6-06.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-06.md` | (introduction) | planner | reference | `src/xerscope/sheets/P6/P6-06.md` | keep |
| `src/xerscope/sheets/P6/P6-06.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-06.md` | keep |
| `src/xerscope/sheets/P6/P6-06.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-06.md` | keep |
| `src/xerscope/sheets/P6/P6-06.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-06.md` | keep |
| `src/xerscope/sheets/P6/P6-06.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-06.md` | keep |
| `src/xerscope/sheets/P6/P6-06.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-06.md` | keep |
| `src/xerscope/sheets/P6/P6-06.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-06.md` | keep |

### src/xerscope/sheets/P6/P6-07.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-07.md` | (introduction) | planner | reference | `src/xerscope/sheets/P6/P6-07.md` | keep |
| `src/xerscope/sheets/P6/P6-07.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-07.md` | keep |
| `src/xerscope/sheets/P6/P6-07.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-07.md` | keep |
| `src/xerscope/sheets/P6/P6-07.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-07.md` | keep |
| `src/xerscope/sheets/P6/P6-07.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-07.md` | keep |
| `src/xerscope/sheets/P6/P6-07.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-07.md` | keep |
| `src/xerscope/sheets/P6/P6-07.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-07.md` | keep |

### src/xerscope/sheets/P6/P6-08.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-08.md` | (introduction) | planner | reference | `src/xerscope/sheets/P6/P6-08.md` | keep |
| `src/xerscope/sheets/P6/P6-08.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-08.md` | keep |
| `src/xerscope/sheets/P6/P6-08.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-08.md` | keep |
| `src/xerscope/sheets/P6/P6-08.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-08.md` | keep |
| `src/xerscope/sheets/P6/P6-08.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-08.md` | keep |
| `src/xerscope/sheets/P6/P6-08.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-08.md` | keep |
| `src/xerscope/sheets/P6/P6-08.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-08.md` | keep |

### src/xerscope/sheets/P6/P6-09.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-09.md` | (introduction) | planner | reference | `src/xerscope/sheets/P6/P6-09.md` | keep |
| `src/xerscope/sheets/P6/P6-09.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-09.md` | keep |
| `src/xerscope/sheets/P6/P6-09.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-09.md` | keep |
| `src/xerscope/sheets/P6/P6-09.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-09.md` | keep |
| `src/xerscope/sheets/P6/P6-09.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-09.md` | keep |
| `src/xerscope/sheets/P6/P6-09.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-09.md` | keep |
| `src/xerscope/sheets/P6/P6-09.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-09.md` | keep |

### src/xerscope/sheets/P6/P6-10a.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-10a.md` | (introduction) | planner | reference | `src/xerscope/sheets/P6/P6-10a.md` | keep |
| `src/xerscope/sheets/P6/P6-10a.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-10a.md` | keep |
| `src/xerscope/sheets/P6/P6-10a.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-10a.md` | keep |
| `src/xerscope/sheets/P6/P6-10a.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-10a.md` | keep |
| `src/xerscope/sheets/P6/P6-10a.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-10a.md` | keep |
| `src/xerscope/sheets/P6/P6-10a.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-10a.md` | keep |
| `src/xerscope/sheets/P6/P6-10a.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-10a.md` | keep |

### src/xerscope/sheets/P6/P6-10b.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-10b.md` | (introduction) | planner | reference | `src/xerscope/sheets/P6/P6-10b.md` | keep |
| `src/xerscope/sheets/P6/P6-10b.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-10b.md` | keep |
| `src/xerscope/sheets/P6/P6-10b.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-10b.md` | keep |
| `src/xerscope/sheets/P6/P6-10b.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-10b.md` | keep |
| `src/xerscope/sheets/P6/P6-10b.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-10b.md` | keep |
| `src/xerscope/sheets/P6/P6-10b.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-10b.md` | keep |
| `src/xerscope/sheets/P6/P6-10b.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-10b.md` | keep |

### src/xerscope/sheets/P6/P6-11.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-11.md` | (introduction) | planner | reference | `src/xerscope/sheets/P6/P6-11.md` | keep |
| `src/xerscope/sheets/P6/P6-11.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-11.md` | keep |
| `src/xerscope/sheets/P6/P6-11.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-11.md` | keep |
| `src/xerscope/sheets/P6/P6-11.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-11.md` | keep |
| `src/xerscope/sheets/P6/P6-11.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-11.md` | keep |
| `src/xerscope/sheets/P6/P6-11.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-11.md` | keep |
| `src/xerscope/sheets/P6/P6-11.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-11.md` | keep |

### src/xerscope/sheets/P6/P6-12.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-12.md` | (introduction) | planner | reference | `src/xerscope/sheets/P6/P6-12.md` | keep |
| `src/xerscope/sheets/P6/P6-12.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-12.md` | keep |
| `src/xerscope/sheets/P6/P6-12.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-12.md` | keep |
| `src/xerscope/sheets/P6/P6-12.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-12.md` | keep |
| `src/xerscope/sheets/P6/P6-12.md` | Baseline to choose | planner | reference | `src/xerscope/sheets/P6/P6-12.md` | keep |
| `src/xerscope/sheets/P6/P6-12.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-12.md` | keep |
| `src/xerscope/sheets/P6/P6-12.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-12.md` | keep |
| `src/xerscope/sheets/P6/P6-12.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-12.md` | keep |

### src/xerscope/sheets/P6/P6-13.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-13.md` | (introduction) | planner | reference | `src/xerscope/sheets/P6/P6-13.md` | keep |
| `src/xerscope/sheets/P6/P6-13.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-13.md` | keep |
| `src/xerscope/sheets/P6/P6-13.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-13.md` | keep |
| `src/xerscope/sheets/P6/P6-13.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-13.md` | keep |
| `src/xerscope/sheets/P6/P6-13.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-13.md` | keep |
| `src/xerscope/sheets/P6/P6-13.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-13.md` | keep |
| `src/xerscope/sheets/P6/P6-13.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-13.md` | keep |

### src/xerscope/sheets/P6/P6-14.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-14.md` | (introduction) | planner | reference | `src/xerscope/sheets/P6/P6-14.md` | keep |
| `src/xerscope/sheets/P6/P6-14.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-14.md` | keep |
| `src/xerscope/sheets/P6/P6-14.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-14.md` | keep |
| `src/xerscope/sheets/P6/P6-14.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-14.md` | keep |
| `src/xerscope/sheets/P6/P6-14.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-14.md` | keep |
| `src/xerscope/sheets/P6/P6-14.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-14.md` | keep |
| `src/xerscope/sheets/P6/P6-14.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-14.md` | keep |

### src/xerscope/sheets/P6/P6-15.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-15.md` | (introduction) | planner | reference | `src/xerscope/sheets/P6/P6-15.md` | keep |
| `src/xerscope/sheets/P6/P6-15.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-15.md` | keep |
| `src/xerscope/sheets/P6/P6-15.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-15.md` | keep |
| `src/xerscope/sheets/P6/P6-15.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-15.md` | keep |
| `src/xerscope/sheets/P6/P6-15.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-15.md` | keep |
| `src/xerscope/sheets/P6/P6-15.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-15.md` | keep |
| `src/xerscope/sheets/P6/P6-15.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-15.md` | keep |

### src/xerscope/sheets/P6/P6-16.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-16.md` | (introduction) | planner | reference | `src/xerscope/sheets/P6/P6-16.md` | keep |
| `src/xerscope/sheets/P6/P6-16.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-16.md` | keep |
| `src/xerscope/sheets/P6/P6-16.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-16.md` | keep |
| `src/xerscope/sheets/P6/P6-16.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-16.md` | keep |
| `src/xerscope/sheets/P6/P6-16.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-16.md` | keep |
| `src/xerscope/sheets/P6/P6-16.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-16.md` | keep |
| `src/xerscope/sheets/P6/P6-16.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-16.md` | keep |

### src/xerscope/sheets/P6/P6-17.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-17.md` | (introduction) | planner | reference | `src/xerscope/sheets/P6/P6-17.md` | keep |
| `src/xerscope/sheets/P6/P6-17.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-17.md` | keep |
| `src/xerscope/sheets/P6/P6-17.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-17.md` | keep |
| `src/xerscope/sheets/P6/P6-17.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-17.md` | keep |
| `src/xerscope/sheets/P6/P6-17.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-17.md` | keep |
| `src/xerscope/sheets/P6/P6-17.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-17.md` | keep |
| `src/xerscope/sheets/P6/P6-17.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-17.md` | keep |

## Open items of the documents to archive

These items are in the documents bound for `docs/archive/`, are not done in the code, and are not in [backlog.md](backlog.md). A backlog entry in the last column is the nearest one: it covers a neighboring point, not the item. `question` marks a question for the maintainer. Code locations were read on the commit that adds this page; the status tables of the documents were not taken as proof.

| Item | Document | What is left | In the code | Nearest backlog entry |
|---|---|---|---|---|
| P6c, baseline domain | `docs/refactor-front-plan.md:22`, `docs/refactor-front/executor-brief.md:10` | `parsed_snapshot`, `cached_pmxml_index` and `EV_BASIS_LABEL` are still in `session.py`, not where the package puts them | `src/xerscope/app/session.py:240`, `src/xerscope/app/session.py:258`, `src/xerscope/app/session.py:191` | `docs/backlog.md:283` (Structure) |
| P7b, R5: one per-session cache | `docs/refactor-front-plan.md:25`, `docs/refactor-front/redesign-and-readings.md:18`, `docs/refactor-front/executor-brief.md:10` | No shared least-recently-used helper: `parsed_snapshot`, `memo` and `hold`/`held` keep three policies; `builtin_standards` is not cached | `src/xerscope/app/session.py:20`, `src/xerscope/app/cache.py:24`, `src/xerscope/app/downloads.py:130`, `src/xerscope/analysis/standards.py:262` | `docs/backlog.md:298` ("One cache policy", for two of the three) |
| P11a, AR-08, AR-12, UF-05: computations and test helpers out of pages | `docs/refactor-front-plan.md:30`, `docs/refactor-front/redesign-and-readings.md:12`, `docs/refactor-front/security-and-uncovered.md:31` | `diagnostic.py` and `expected_finish_forms.py` are still in `app/`; `INDEX_ALERT` and `PPC_TARGET` are in `viz/charts.py`; `unknown_acronyms` is in the package for the tests only | `src/xerscope/viz/charts.py:57`, `src/xerscope/app/glossary.py:131`, `src/xerscope/app/diagnostic.py:36` | `docs/backlog.md:298` (views only) |
| P11b, AR-04: data date of a baseline file in the anonymised extract | `docs/refactor-front-plan.md:31`, `docs/refactor-front/redesign-and-readings.md:12` | `_data_date` reads `last_recalc_date` only, without the model's fallback on the planned start | `src/xerscope/app/views/export.py:75` | none |
| P12a, R3: split of `ui.py` | `docs/refactor-front-plan.md:32`, `docs/refactor-front/redesign-and-readings.md:16`, `docs/refactor-front/executor-brief.md:10` | `ui.py` still holds `runtime_table` and `filter_rows`; `tests/test_table_filters.py` still imports `ui`; no separate formatting module | `src/xerscope/app/ui.py:67`, `src/xerscope/app/ui.py:1063`, `tests/test_table_filters.py:6` | `docs/backlog.md:283` (Structure) |
| P12b: one way to hide a missing value | `docs/refactor-front-plan.md:33`, `docs/refactor-front/executor-brief.md:10` | `blank_missing`, `numbers_as_text` and the `placeholder` all remain | `src/xerscope/app/ui.py:622`, `src/xerscope/app/ui.py:638` | none |
| P18, Q4: messages | `docs/refactor-front-plan.md:40`, `docs/quality-plan.md:134`, `docs/refactor-front/executor-brief.md:10` | Messages outside the sidebar and the page headers, and the rule in CONTRIBUTING.md, are open; for example "Pick one in the sidebar" where the baseline is picked in a window, and a server path with an environment variable in a user error; the long error repeated per file that the audit saw was not looked for | `src/xerscope/app/views/health.py:535`, `src/xerscope/app/files_window.py:139` | none |
| File picker slow to open | `docs/refactor-front-plan.md:46`, `docs/refactor-front/security-and-uncovered.md:35`, `docs/refactor-front/executor-brief.md:10` | The header read still walks the file to `%E` | `src/xerscope/xer/parser.py:245`, `src/xerscope/app/files_window.py:45` | `docs/backlog.md:177` (another cost of large files) |
| CS-05: style selectors against widget keys | `docs/refactor-front/security-and-uncovered.md:25` | No test compares the `st-key-` selectors of `style.css` with the keys in `app/` | `tests/test_app.py:120`, `src/xerscope/app/style.css` | none |
| Security review, cases no test covers | `docs/refactor-front-plan.md:260` | Upload above the cap, PMXML or binary content named `.xer` through the page, `load_header` on fuzzed input | `tests/test_fuzz_parser.py:132` | `docs/backlog.md:175` (upload path) |
| Unverified claims of the front audit | `docs/refactor-front-plan.md:2330` | Phone rendering of the milestone trend and of the Gantt below 480 px, `placeholder` alone for a dash, Markdown in option labels, a rule given an absurd audit value, the 40 MB header-scan figure | `src/xerscope/app/views/audit.py:81`, `src/xerscope/app/code_picker.py:46` | none |
| ANALYSIS-10: 06A506a flags outside its population | `docs/quality-plan.md:37` | Flagged rows come from all activities, the checked rows only from those with an actual start | `src/xerscope/analysis/decm/schedule_metrics.py:397`, `src/xerscope/analysis/decm/schedule_metrics.py:398` | `docs/backlog.md:34` (DECM conformance; no line for this) |
| TOOLS-05: numeric Activity IDs not searched by the anonymiser | `docs/quality-plan.md:38` | Only values of three characters or more with a letter are looked for in an output | `src/xerscope/anonymize.py:188` | none |
| TOOLS-11: a `v*` tag publishes without the pull request gates | `docs/quality-plan.md:39` | The publish job waits for eight jobs of `tests`; no step checks that the tag is on `main`, and the pull-request-only checks do not run | `.github/workflows/tests.yml:572` | none |
| TOOLS-12: every `ValueError` reads as bad input | `docs/quality-plan.md:40` | `cli.main` turns any `ValueError` or `OSError` into an input message | `src/xerscope/cli.py:1055` | none |
| FEAT-07: Debug and PPC read the window's baseline | `docs/quality-plan.md:42` | Health, Audit and Gantt read `baseline_for_checks`; Debug and the PPC progress delta read `baseline_for` | `src/xerscope/app/views/debug.py:57`, `src/xerscope/app/views/ppc.py:361` | none |
| PERF-06: critical path test run twice per update | `docs/quality-plan.md:62` | DCMA-12 and 06A401a each call the test; nothing keeps its result | `src/xerscope/analysis/rules.py:850`, `src/xerscope/analysis/dcma/fourteen_point.py:386`, `src/xerscope/analysis/decm/schedule_metrics.py:285` | none |
| PERF-10: weekly commitments recomputed | `docs/quality-plan.md:69` | `missed_commitments`, `ppc_series` and `lookahead_series` each call `committed` on the same weeks | `src/xerscope/analysis/progress.py:204`, `src/xerscope/analysis/progress.py:404` | none |
| PERF-08, maintainer's call: standards scored when the Overview is drawn | `docs/quality-plan.md:71` | With background jobs on, the score job starts by itself | `src/xerscope/app/views/overview.py:206` | none (`question`) |
| PERF-11: Debug block 14 computed while closed | `docs/quality-plan.md:75` | The variants are generated inside an expander that does not stop the run | `src/xerscope/app/views/debug.py:606` | none |
| PERF-03, PERF-05, PERF-12, ANALYSIS-11: engine performance | `docs/quality-plan.md:84` | `compare_assignments` is not cached; `progress.py` imports `performance_pct` inside a function; the cost of the engine's result and of `weekly_gains` was not measured again | `src/xerscope/analysis/integrity.py:323`, `src/xerscope/app/diagnostic.py:349`, `src/xerscope/analysis/progress.py:588`, `src/xerscope/analysis/cpm.py:2155`, `src/xerscope/analysis/evm.py:1068` | none |
| TST-15: call counts that bound each fixed page | `docs/quality-plan.md:93` | Some pages have counts; none bounds `cpm.schedule` or `to_datetime` | `tests/test_app_cache.py:447` | none |
| Q3, structure option B: package splits | `docs/quality-plan.md:97`, `docs/structure-proposal.md:11`, `docs/structure-proposal.md:331` | `app/baseline/` and `app/files/`, `ui` sub-package, `views/debug` and `views/gantt` as functions, `xer/model` split, `cli` package, `analysis` sub-packages, test files per page | `src/xerscope/xer/model.py:601`, `src/xerscope/cli.py:1045`, `src/xerscope/app/ui.py:67` | `docs/backlog.md:283` (Structure: complexity and duplications only) |
| Structure: serialisers in the Power BI module | `docs/structure-proposal.md:17` | `anonymize` imports `csv_bytes` and `zip_frames` from `export` | `src/xerscope/anonymize.py:53` | `docs/backlog.md:283` (Structure) |
| Structure: test files used as libraries | `docs/structure-proposal.md:22` | Test modules import from other `test_*` modules | `tests/test_app.py:37`, `tests/test_report.py:13` | none |
| TOOLS-08: practice counts not ratcheted | `docs/quality-plan.md:127` | `scripts/fitness.py` counts neither file length, function length, nesting nor names | `scripts/fitness.py:44` | `docs/backlog.md:285` (complexity hotspots) |
| TOOLS-07: demo series without several shapes | `docs/quality-plan.md:146` | No Project Baseline in a file, GUID, calendar exception, Must Finish By, cost or SF link in the demo | `src/xerscope/sample.py:807` | none |
| `question`: the other items of the tests tracks | `docs/quality-plan.md:157` | TST-01 to TST-18 and the front audit's points are tracked in reports outside the repository: which are still open? | none | none |
| CS-04: one block of narrow-screen styles | `docs/refactor-front/security-and-uncovered.md:24`, `docs/refactor-front-plan.md:29` | `style.css` holds two `@media (max-width: 640px)` blocks where the documents report one | `src/xerscope/app/style.css:328`, `src/xerscope/app/style.css:359` | none |
| Structure PR 0a: fitness baseline not regenerated | `docs/structure-proposal.md:339` | 15 modules of `src/xerscope` have no entry in the baseline, `analysis/readings.py` among them | `tests/fitness_baseline.json:1` | none |
| Front findings of the packages marked Done, not verified one by one | `docs/refactor-front-plan.md:1509` | The identifiers of appendix D under a package marked Done were proven by package only, not finding by finding | none | none |
| The archive across projects (ADR-0032, Proposed) | `docs/rewrite-study.md:224`, `docs/adr/0032-archive-with-project-key-and-movement-journal.md:5` | Pull requests 0 to 11: ingest, catalogue, journal, per-project rights, purge | none (no `src/xerscope/archive/`) | none |
| `question`, rewrite study | `docs/rewrite-study.md:257` | Option (b) first, or (c) from the start? | none | none |
| `question`, rewrite study | `docs/rewrite-study.md:258` | Who may link or split two P6 identities into one project key, and from where? | none | none |
| `question`, rewrite study | `docs/rewrite-study.md:260` | Journal pairs of consecutive updates only, or also pairs further apart? | none | none |
| `question`, rewrite study | `docs/rewrite-study.md:261` | How long is `raw/` kept, and does a purge erase the journal? | none | none |
| `question`, rewrite study | `docs/rewrite-study.md:263` | RTO, RPO, place of the backup and frequency of the restore drill? | none | none |
| `question`, rewrite study | `docs/rewrite-study.md:265` | Until per-project rights exist, does every reader read every project; may the remote app write decisions? | none | none |
| `question`, rewrite study | `docs/rewrite-study.md:267` | Is an encrypted volume unlocked by hand after a restart acceptable? | none | none |
| `question`, rewrite study | `docs/rewrite-study.md:269` | Does the purge policy of 2026-11-24 apply to an archive deployment? | none | none |
| `question`, rewrite study | `docs/rewrite-study.md:271` | Does P6 keep only stored period values (to confirm in the Oracle help)? | none | none |
| `question`, structure proposal | `docs/structure-proposal.md:410` | Keep no re-exports in `xer/model.py`, or route importers through `xerscope.xer`? | `src/xerscope/xer/model.py:601` | `docs/backlog.md:283` (Structure) |
| `question`, structure proposal | `docs/structure-proposal.md:411` | P11a: send `diagnostic` to `app/debug/`, to a new top-level layer, or allow `analysis` to import `config` by an ADR? | `src/xerscope/app/diagnostic.py:45` | `docs/backlog.md:283` (Structure) |
| `question`, structure proposal | `docs/structure-proposal.md:416` | Split `cli` into `common` and `ask` only, or one module per group of subcommands? | `src/xerscope/cli.py:1045` | `docs/backlog.md:283` (Structure) |
| `question`, structure proposal | `docs/structure-proposal.md:417` | Keep `crosscheck.py`, or fold it into `verify/__init__.py`? | `src/xerscope/crosscheck.py:1` | `docs/backlog.md:283` (Structure) |
| `question`, structure proposal | `docs/structure-proposal.md:418` | Make `xer/pmxml/` a sub-package? | `src/xerscope/xer/pmxml.py:624` | `docs/backlog.md:283` (Structure) |
| `question`, structure proposal | `docs/structure-proposal.md:419` | Move the shared helpers of `rules.py` to their own module? | `src/xerscope/analysis/rules.py:844` | `docs/backlog.md:283` (Structure) |
| `question`, structure proposal | `docs/structure-proposal.md:420` | Do `app/widgets/`, `app/sidebar/` and a split of `ui.py`? | `src/xerscope/app/ui.py:67` | `docs/backlog.md:283` (Structure) |
| `question`, structure proposal | `docs/structure-proposal.md:421` | Sort `tests/` into sub-folders? | `tests/conftest.py:40` | `docs/backlog.md:283` (Structure) |
| `question`, structure proposal | `docs/structure-proposal.md:425` | Keep the prefix in names inside sub-packages? | `src/xerscope/app/baseline_file.py:1` | `docs/backlog.md:283` (Structure) |
| `question`, structure proposal | `docs/structure-proposal.md:426` | Take `critical_path_test` out of `cpm.py`? | `src/xerscope/analysis/cpm.py:2615` | `docs/backlog.md:283` (Structure) |
| `question`, structure proposal | `docs/structure-proposal.md:427` | Add `cli/__main__.py` when `cli` becomes a package? | `src/xerscope/cli.py:1045` | `docs/backlog.md:283` (Structure) |

## Statements that contradict the code

These statements are listed, not corrected. Read in full or nearly: README.md, CONTRIBUTING.md, `docs/user-guide.md` (except parts of its command line and web app reference), `docs/it-deployment-guide.md`, `docs/deploy.md`, `docs/security.md`, `docs/report.md`, `docs/backlog.md` and `docs/quality-plan.md`; the other documents, French pages included, were read in part or only through checks of names, commands, variables, labels and figures, so this list is not exhaustive.

### Documents that stay current

| Document | It says | Code | The code does |
|---|---|---|---|
| `docs/user-guide.md:317`, `docs/user-guide.md:938`, `docs/user-guide.fr.md:370`, `docs/user-guide.fr.md:1072` | The command line has 14 commands | `src/xerscope/cli.py:1035`, `src/xerscope/cli.py:1049` | `xerscope --help` lists 13, and so does the table of the guide |
| `docs/user-guide.md:1021`, `docs/user-guide.fr.md:1156` | The option table, which holds every option, gives `sample` only `--out` and `--weeks` | `src/xerscope/cli.py:756` | `sample` also takes `--units` |
| `docs/user-guide.md:1024`, `docs/user-guide.fr.md:1159` | `--project` belongs to seven commands, `dalux` not among them | `src/xerscope/cli.py:943` | `dalux` takes `--project` too |
| `docs/user-guide.md:1468`, `docs/user-guide.fr.md:1623` | "xerscope has no login" | `src/xerscope/app/sign_in.py:303`, `deploy/compose.yaml:177` | The remote stack requires a signed-in reader (the sentence holds for a local run only) |
| `docs/report.md:40` | `READINGS` is in `analysis/explain.py` | `src/xerscope/analysis/readings.py:467` | `READINGS` is in `analysis/readings.py` |
| `docs/architecture.md:740` | `tests/ask/` holds `dev.toml`, `heldout.toml` and `cases.toml` | `tests/golden/ask.json:1` | No `tests/ask/` folder; the Ask sentences are in `tests/golden/ask.json` |
| `docs/deploy.md:247` | A standard of your own "is read at each start" | `src/xerscope/app/state.py:212` | The folder is read again each time a page asks for the standards (the user guide says so) |
| `docs/deploy.md:385`, `README.md:105` | Nothing but a tag on `main` publishes a version; a release is a git tag on `main` | `.github/workflows/tests.yml:11`, `.github/workflows/tests.yml:577` | A `v*` tag on any commit publishes the version once the jobs pass; nothing checks that the tag is on `main` |
| `docs/deploy.md:24` | Seven containers, then "A fourth, `lexicon-init`" | `deploy/compose.yaml:109`, `deploy/compose.yaml:132` | Nine services: seven that run, plus `issuer-keys` (once at each start, not named here) and `lexicon-init` (on demand) |
| `docs/backlog.md:206` | Tailscale is pinned by tag, not digest, in `deploy/compose.yaml` | `deploy/compose.yaml:48`, `deploy/tailscale/Dockerfile:33` | The service runs the project's `xerscope-tailscale` image, built from a base pinned by digest; the default tag is `latest` |
| `docs/backlog.md:285` | `_code_items` 15 and `_parse_metric` 12 are above complexity 10 | `src/xerscope/analysis/standards.py:157` | `ruff check src --select C901` reports nothing, and no `_code_items` exists |
| `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md:73` | Unknown codes are warned by `_warn_unknown_codes` | `src/xerscope/xer/model.py:299` | The function is `_p6_codes` |
| `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md:7` | The scope holds two Trivy exception files | `.github/workflows/tests.yml:542` | Neither file exists; the scans run with no exception file |
| `docs/it-deployment-guide.md:35`, `docs/it-deployment-guide.fr.md:36` | Option C is Tailscale, Caddy and the app | `deploy/compose.yaml:213`, `deploy/compose.yaml:278`, `deploy/compose.yaml:322` | It also runs oauth2-proxy, Pocket ID, a second Tailscale node and a second Caddy |
| `docs/it-deployment-guide.md:216`, `docs/it-deployment-guide.md:297`, `docs/it-deployment-guide.md:462`, `docs/it-deployment-guide.md:1021`, `docs/it-deployment-guide.fr.md:231`, `docs/it-deployment-guide.fr.md:320`, `docs/it-deployment-guide.fr.md:494`, `docs/it-deployment-guide.fr.md:1084` | The app has no authentication; option C has one shared `basic_auth` login | `src/xerscope/app/sign_in.py:303`, `deploy/compose.yaml:177` | Each reader signs in with a passkey (ADR-0031); the app checks the reader |
| `docs/it-deployment-guide.md:520`, `docs/it-deployment-guide.md:559`, `docs/it-deployment-guide.md:832`, `docs/it-deployment-guide.fr.md:556`, `docs/it-deployment-guide.fr.md:596`, `docs/it-deployment-guide.fr.md:885` | `.env` holds `XERSCOPE_USER` and `XERSCOPE_PASSWORD_HASH`; 13 variables | `deploy/compose.yaml:86`, `deploy/.env.example:8`, `deploy/compose.yaml:226` | Neither variable exists; the stack needs the two host names, the two paths, the OIDC client id and files in `secrets/` |
| `docs/it-deployment-guide.md:229`, `docs/it-deployment-guide.md:733`, `docs/it-deployment-guide.fr.md:244`, `docs/it-deployment-guide.fr.md:778` | Build stages on `uv:0.13.8`; Streamlit 1.67.0, pandas 3.1.1, plotly 7.1.0 | `Dockerfile:28`, `uv.lock:2647`, `uv.lock:1795`, `uv.lock:1903` | `uv:0.14.0`; Streamlit 1.69.0, pandas 3.1.2, plotly 7.2.0 |
| `docs/it-deployment-guide.md:230`, `docs/it-deployment-guide.fr.md:245` | `golang.org/x/net` replaced by v0.63.0 | `deploy/caddy/Dockerfile:41` | v0.64.0 |
| `docs/it-deployment-guide.md:231`, `docs/it-deployment-guide.md:930`, `docs/it-deployment-guide.fr.md:246`, `docs/it-deployment-guide.fr.md:989` | The Tailscale image is not built by the project: v1.104.7, pinned by tag | `deploy/tailscale/Dockerfile:33`, `.github/workflows/image.yml:58` | The project builds it over v1.106.6, pinned by digest |
| `docs/it-deployment-guide.md:678`, `docs/it-deployment-guide.fr.md:720` | `image.yml` publishes two images | `.github/workflows/image.yml:56`, `.github/workflows/image.yml:60` | It publishes five |
| `docs/it-deployment-guide.md:754`, `docs/it-deployment-guide.md:1030`, `docs/it-deployment-guide.fr.md:801`, `docs/it-deployment-guide.fr.md:1093` | Two dated Trivy exceptions for the Tailscale image | `.github/workflows/tests.yml:542` | No exception file |
| `docs/it-deployment-guide.md:987`, `docs/it-deployment-guide.fr.md:1048` | The app's code has no logging call | `src/xerscope/app/sign_in.py:57` | `sign_in.py` logs sign-ins and refusals to `xerscope.sign_in` |
| `tests/test_readable_code.py:25` | The nesting rule is on line 80 of `CONTRIBUTING.md` | `CONTRIBUTING.md:81` | It is on line 81 |

### Documents to archive

| Document | It says | Code | The code does |
|---|---|---|---|
| `docs/refactor-front-plan.md:34` | `READINGS` in `analysis/explain.py`, 51 keys | `src/xerscope/analysis/readings.py:467` | In `analysis/readings.py`, 90 keys |
| `docs/refactor-front-plan.md:41`, `docs/refactor-front/security-and-uncovered.md:16` | An Ask pick is kept in `suggested/`, documented in deploy.md §10 | `docs/adr/0042-ask-proposes-filters-the-reader-picks.md:35`, `docs/deploy.md:542` | The app writes nothing; `suggested/` is gone |
| `docs/refactor-front/security-and-uncovered.md:13` | SE-03 open: the CSP has no `script-src` | `deploy/Caddyfile:49` | The policy has `script-src` with a hash |
| `docs/refactor-front-plan.md:38`, `docs/refactor-front/security-and-uncovered.md:21` | P16b / GX-04 open: every link walked per row window, `resize` calls `render()` | `src/xerscope/viz/gantt.js:685`, `src/xerscope/viz/gantt.js:903` | Links are routed once per drawing; a resize redraws only when the room changed |
| `docs/refactor-front/executor-brief.md:13` | The workflow pins ruff 0.17.4 | `.github/workflows/tests.yml:44` | ruff 0.17.8 |

### Questions, not contradictions

| Document | Question |
|---|---|
| `README.md:95` | "Seven settings are required": Compose enforces five (`deploy/compose.yaml:86`, `deploy/compose.yaml:88`, `deploy/compose.yaml:226`) and the two auth keys are needed at the first start only (`deploy/compose.yaml:51`, `deploy/compose.yaml:326`). Does the sentence count these seven? |
| `docs/report.md:4` | Is there a French report guide, `manuel/guide-rapport.md`, in a separate documentation repository? This repository holds no such file, and the user guide covers the report. |
| `docs/adr/README.md:60`, `docs/adr/README.md:76` | ADR-0031, 0033 to 0038, 0040, 0041, 0044 and 0045 read `Proposed` while their code is in the tree: are they accepted? |
