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
| `README.md` | Deployment | IT | how-to | `docs/how-to/deploy-remote-stack.md` | link: to docs/deploy.md §1 to §7 (moved to deploy-remote-stack.md) and docs/it-deployment-guide.md, Flow matrix (moved to reference/deployment.md); the funnel status command is in docs/it-deployment-guide.md, Install and start option C |
| `README.md` | Documentation | planner, developer | reference | `README.md` | merge: with User documentation above into one index by kind |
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
| `docs/user-guide.md` | ↳ Command line | planner | reference | `docs/reference/command-line.md` | move |
| `docs/user-guide.md` | ↳ Web app | planner | reference | `docs/reference/web-app.md` | move |
| `docs/user-guide.md` | ↳ Environment variables | planner, IT | reference | `docs/reference/settings.md` | move |
| `docs/user-guide.md` | ↳ Standards | planner | reference | `docs/reference/concepts.md` | move |
| `docs/user-guide.md` | ↳ Fixed values and sizes | planner | reference | `docs/reference/settings.md` | move |
| `docs/user-guide.md` | Troubleshooting | planner | how-to | `docs/how-to/troubleshoot.md` | move |
| `docs/user-guide.md` | Limits | planner | reference | `docs/reference/limits.md` | move |
| `docs/user-guide.md` | Glossary and related documents | planner | reference | see the rows below | split |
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
| `docs/user-guide.fr.md` | ↳ Ligne de commande | planner | reference | `docs/reference/command-line.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Application web | planner | reference | `docs/reference/web-app.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Variables d'environnement | planner, IT | reference | `docs/reference/settings.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Standards | planner | reference | `docs/reference/concepts.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Valeurs fixes et tailles | planner | reference | `docs/reference/settings.fr.md` | move |
| `docs/user-guide.fr.md` | Dépannage | planner | how-to | `docs/how-to/troubleshoot.fr.md` | move |
| `docs/user-guide.fr.md` | Limites | planner | reference | `docs/reference/limits.fr.md` | move |
| `docs/user-guide.fr.md` | Glossaire et documents associés | planner | reference | see the rows below | split |
| `docs/user-guide.fr.md` | ↳ Glossaire | planner | reference | `docs/reference/glossary.fr.md` | move |
| `docs/user-guide.fr.md` | ↳ Documents associés | planner | reference | `README.md` | drop: duplicate of README.md, User documentation and Documentation (every document listed there is in one of the two tables or the line under them) |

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
| `docs/architecture.md` | ↳ module table | developer | reference | `docs/reference/modules.md` | move |
| `docs/architecture.md` | ↳ the reasons (baseline sources, populations, rules) | developer | explanation | `docs/explanation/architecture.md` | move |
| `docs/architecture.md` | ↳ `verify/`: independent checks, strongest source first | developer | reference | `docs/reference/modules.md` | move |
| `docs/architecture.md` | 6. `viz/`: figures | developer | explanation | see the rows below | split |
| `docs/architecture.md` | ↳ the reasons and contracts | developer | explanation | `docs/explanation/architecture.md` | move |
| `docs/architecture.md` | ↳ the module, function and test lists | developer | reference | `docs/reference/modules.md` | move |
| `docs/architecture.md` | 7. `app/`: Streamlit | developer | reference | see the rows below | split |
| `docs/architecture.md` | ↳ module and page lists | developer | reference | `docs/reference/modules.md` | move |
| `docs/architecture.md` | ↳ layer rules and import edges (tests/test_architecture.py reads the import edges sentence) | developer | explanation | `docs/explanation/architecture.md` | move |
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
| `docs/adr/0001-layered-architecture-one-way-data-flow.md` | Context | developer | explanation | `docs/adr/0001-layered-architecture-one-way-data-flow.md` | keep |
| `docs/adr/0001-layered-architecture-one-way-data-flow.md` | Options considered | developer | explanation | `docs/adr/0001-layered-architecture-one-way-data-flow.md` | keep |
| `docs/adr/0001-layered-architecture-one-way-data-flow.md` | Decision | developer | explanation | `docs/adr/0001-layered-architecture-one-way-data-flow.md` | keep |
| `docs/adr/0001-layered-architecture-one-way-data-flow.md` | Consequences | developer | explanation | `docs/adr/0001-layered-architecture-one-way-data-flow.md` | keep |
| `docs/adr/0001-layered-architecture-one-way-data-flow.md` | Verification | developer | explanation | `docs/adr/0001-layered-architecture-one-way-data-flow.md` | keep |
| `docs/adr/0001-layered-architecture-one-way-data-flow.md` | References | developer | explanation | `docs/adr/0001-layered-architecture-one-way-data-flow.md` | keep |

### docs/adr/0002-format-parser-then-p6-model-with-load-contract.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | Context | developer | explanation | `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | keep |
| `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | Options considered | developer | explanation | `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | keep |
| `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | Decision | developer | explanation | `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | keep |
| `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | Consequences | developer | explanation | `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | keep |
| `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | Verification | developer | explanation | `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | keep |
| `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | References | developer | explanation | `docs/adr/0002-format-parser-then-p6-model-with-load-contract.md` | keep |

### docs/adr/0003-activity-identity-by-task-code.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0003-activity-identity-by-task-code.md` | Context | developer | explanation | `docs/adr/0003-activity-identity-by-task-code.md` | keep |
| `docs/adr/0003-activity-identity-by-task-code.md` | Options considered | developer | explanation | `docs/adr/0003-activity-identity-by-task-code.md` | keep |
| `docs/adr/0003-activity-identity-by-task-code.md` | Decision | developer | explanation | `docs/adr/0003-activity-identity-by-task-code.md` | keep |
| `docs/adr/0003-activity-identity-by-task-code.md` | Consequences | developer | explanation | `docs/adr/0003-activity-identity-by-task-code.md` | keep |
| `docs/adr/0003-activity-identity-by-task-code.md` | Verification | developer | explanation | `docs/adr/0003-activity-identity-by-task-code.md` | keep |
| `docs/adr/0003-activity-identity-by-task-code.md` | References | developer | explanation | `docs/adr/0003-activity-identity-by-task-code.md` | keep |

### docs/adr/0004-hours-stored-working-days-on-activity-calendar.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | Context | developer | explanation | `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | keep |
| `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | Options considered | developer | explanation | `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | keep |
| `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | Decision | developer | explanation | `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | keep |
| `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | Consequences | developer | explanation | `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | keep |
| `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | Verification | developer | explanation | `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | keep |
| `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | References | developer | explanation | `docs/adr/0004-hours-stored-working-days-on-activity-calendar.md` | keep |

### docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | Context | developer | explanation | `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | keep |
| `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | Options considered | developer | explanation | `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | keep |
| `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | Decision | developer | explanation | `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | keep |
| `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | Consequences | developer | explanation | `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | keep |
| `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | Verification | developer | explanation | `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | keep |
| `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | References | developer | explanation | `docs/adr/0005-p6-professional-as-reference-sources-settle-behaviour.md` | keep |

### docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | Context | developer | explanation | `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | keep |
| `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | Options considered | developer | explanation | `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | keep |
| `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | Decision | developer | explanation | `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | keep |
| `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | Consequences | developer | explanation | `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | keep |
| `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | Verification | developer | explanation | `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | keep |
| `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | References | developer | explanation | `docs/adr/0006-weekly-series-store-one-snapshot-per-data-date.md` | keep |

### docs/adr/0007-own-cpm-engine-validated-against-p6.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | Context | developer | explanation | `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | keep |
| `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | Options considered | developer | explanation | `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | keep |
| `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | Decision | developer | explanation | `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | keep |
| `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | Consequences | developer | explanation | `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | keep |
| `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | Verification | developer | explanation | `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | keep |
| `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | References | developer | explanation | `docs/adr/0007-own-cpm-engine-validated-against-p6.md` | keep |

### docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | Context | developer | explanation | `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | keep |
| `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | Options considered | developer | explanation | `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | keep |
| `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | Decision | developer | explanation | `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | keep |
| `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | Consequences | developer | explanation | `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | keep |
| `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | Verification | developer | explanation | `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | keep |
| `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | References | developer | explanation | `docs/adr/0008-evidence-hierarchy-oracle-markers-and-floors.md` | keep |

### docs/adr/0009-standards-as-toml-one-function-per-check.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0009-standards-as-toml-one-function-per-check.md` | Context | developer | explanation | `docs/adr/0009-standards-as-toml-one-function-per-check.md` | keep |
| `docs/adr/0009-standards-as-toml-one-function-per-check.md` | Options considered | developer | explanation | `docs/adr/0009-standards-as-toml-one-function-per-check.md` | keep |
| `docs/adr/0009-standards-as-toml-one-function-per-check.md` | Decision | developer | explanation | `docs/adr/0009-standards-as-toml-one-function-per-check.md` | keep |
| `docs/adr/0009-standards-as-toml-one-function-per-check.md` | Consequences | developer | explanation | `docs/adr/0009-standards-as-toml-one-function-per-check.md` | keep |
| `docs/adr/0009-standards-as-toml-one-function-per-check.md` | Verification | developer | explanation | `docs/adr/0009-standards-as-toml-one-function-per-check.md` | keep |
| `docs/adr/0009-standards-as-toml-one-function-per-check.md` | References | developer | explanation | `docs/adr/0009-standards-as-toml-one-function-per-check.md` | keep |

### docs/adr/0010-traced-numbers-named-populations-and-explanations.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | Context | developer | explanation | `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | keep |
| `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | Options considered | developer | explanation | `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | keep |
| `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | Decision | developer | explanation | `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | keep |
| `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | Consequences | developer | explanation | `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | keep |
| `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | Verification | developer | explanation | `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | keep |
| `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | References | developer | explanation | `docs/adr/0010-traced-numbers-named-populations-and-explanations.md` | keep |

### docs/adr/0011-golden-characterization-tests.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0011-golden-characterization-tests.md` | Context | developer | explanation | `docs/adr/0011-golden-characterization-tests.md` | keep |
| `docs/adr/0011-golden-characterization-tests.md` | Options considered | developer | explanation | `docs/adr/0011-golden-characterization-tests.md` | keep |
| `docs/adr/0011-golden-characterization-tests.md` | Decision | developer | explanation | `docs/adr/0011-golden-characterization-tests.md` | keep |
| `docs/adr/0011-golden-characterization-tests.md` | Consequences | developer | explanation | `docs/adr/0011-golden-characterization-tests.md` | keep |
| `docs/adr/0011-golden-characterization-tests.md` | Verification | developer | explanation | `docs/adr/0011-golden-characterization-tests.md` | keep |
| `docs/adr/0011-golden-characterization-tests.md` | References | developer | explanation | `docs/adr/0011-golden-characterization-tests.md` | keep |

### docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | Context | developer | explanation | `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | keep |
| `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | Options considered | developer | explanation | `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | keep |
| `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | Decision | developer | explanation | `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | keep |
| `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | Consequences | developer | explanation | `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | keep |
| `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | Verification | developer | explanation | `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | keep |
| `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | References | developer | explanation | `docs/adr/0012-code-fitness-ratchet-and-proof-of-moves.md` | keep |

### docs/adr/0013-mutation-testing-weekly-baseline.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0013-mutation-testing-weekly-baseline.md` | Context | developer | explanation | `docs/adr/0013-mutation-testing-weekly-baseline.md` | keep |
| `docs/adr/0013-mutation-testing-weekly-baseline.md` | Options considered | developer | explanation | `docs/adr/0013-mutation-testing-weekly-baseline.md` | keep |
| `docs/adr/0013-mutation-testing-weekly-baseline.md` | Decision | developer | explanation | `docs/adr/0013-mutation-testing-weekly-baseline.md` | keep |
| `docs/adr/0013-mutation-testing-weekly-baseline.md` | Consequences | developer | explanation | `docs/adr/0013-mutation-testing-weekly-baseline.md` | keep |
| `docs/adr/0013-mutation-testing-weekly-baseline.md` | Verification | developer | explanation | `docs/adr/0013-mutation-testing-weekly-baseline.md` | keep |
| `docs/adr/0013-mutation-testing-weekly-baseline.md` | References | developer | explanation | `docs/adr/0013-mutation-testing-weekly-baseline.md` | keep |

### docs/adr/0014-no-real-schedule-in-repository.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0014-no-real-schedule-in-repository.md` | Context | developer | explanation | `docs/adr/0014-no-real-schedule-in-repository.md` | keep |
| `docs/adr/0014-no-real-schedule-in-repository.md` | Options considered | developer | explanation | `docs/adr/0014-no-real-schedule-in-repository.md` | keep |
| `docs/adr/0014-no-real-schedule-in-repository.md` | Decision | developer | explanation | `docs/adr/0014-no-real-schedule-in-repository.md` | keep |
| `docs/adr/0014-no-real-schedule-in-repository.md` | Consequences | developer | explanation | `docs/adr/0014-no-real-schedule-in-repository.md` | keep |
| `docs/adr/0014-no-real-schedule-in-repository.md` | Verification | developer | explanation | `docs/adr/0014-no-real-schedule-in-repository.md` | keep |
| `docs/adr/0014-no-real-schedule-in-repository.md` | References | developer | explanation | `docs/adr/0014-no-real-schedule-in-repository.md` | keep |

### docs/adr/0015-anonymised-downloads-by-default.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0015-anonymised-downloads-by-default.md` | Context | developer | explanation | `docs/adr/0015-anonymised-downloads-by-default.md` | keep |
| `docs/adr/0015-anonymised-downloads-by-default.md` | Options considered | developer | explanation | `docs/adr/0015-anonymised-downloads-by-default.md` | keep |
| `docs/adr/0015-anonymised-downloads-by-default.md` | Decision | developer | explanation | `docs/adr/0015-anonymised-downloads-by-default.md` | keep |
| `docs/adr/0015-anonymised-downloads-by-default.md` | Consequences | developer | explanation | `docs/adr/0015-anonymised-downloads-by-default.md` | keep |
| `docs/adr/0015-anonymised-downloads-by-default.md` | Verification | developer | explanation | `docs/adr/0015-anonymised-downloads-by-default.md` | keep |
| `docs/adr/0015-anonymised-downloads-by-default.md` | References | developer | explanation | `docs/adr/0015-anonymised-downloads-by-default.md` | keep |

### docs/adr/0016-streamlit-web-app-pages-compose-analyses.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | Context | developer | explanation | `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | keep |
| `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | Options considered | developer | explanation | `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | keep |
| `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | Decision | developer | explanation | `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | keep |
| `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | Consequences | developer | explanation | `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | keep |
| `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | Verification | developer | explanation | `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | keep |
| `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | References | developer | explanation | `docs/adr/0016-streamlit-web-app-pages-compose-analyses.md` | keep |

### docs/adr/0017-background-loading-worker-processes-and-session-memo.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | Context | developer | explanation | `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | keep |
| `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | Options considered | developer | explanation | `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | keep |
| `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | Decision | developer | explanation | `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | keep |
| `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | Consequences | developer | explanation | `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | keep |
| `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | Verification | developer | explanation | `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | keep |
| `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | References | developer | explanation | `docs/adr/0017-background-loading-worker-processes-and-session-memo.md` | keep |

### docs/adr/0018-baseline-read-per-page-with-kind-and-source.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | Context | developer | explanation | `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | keep |
| `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | Options considered | developer | explanation | `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | keep |
| `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | Decision | developer | explanation | `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | keep |
| `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | Consequences | developer | explanation | `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | keep |
| `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | Verification | developer | explanation | `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | keep |
| `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | References | developer | explanation | `docs/adr/0018-baseline-read-per-page-with-kind-and-source.md` | keep |

### docs/adr/0019-p6-xml-export-for-baselines.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0019-p6-xml-export-for-baselines.md` | Context | developer | explanation | `docs/adr/0019-p6-xml-export-for-baselines.md` | keep |
| `docs/adr/0019-p6-xml-export-for-baselines.md` | Options considered | developer | explanation | `docs/adr/0019-p6-xml-export-for-baselines.md` | keep |
| `docs/adr/0019-p6-xml-export-for-baselines.md` | Decision | developer | explanation | `docs/adr/0019-p6-xml-export-for-baselines.md` | keep |
| `docs/adr/0019-p6-xml-export-for-baselines.md` | Consequences | developer | explanation | `docs/adr/0019-p6-xml-export-for-baselines.md` | keep |
| `docs/adr/0019-p6-xml-export-for-baselines.md` | Verification | developer | explanation | `docs/adr/0019-p6-xml-export-for-baselines.md` | keep |
| `docs/adr/0019-p6-xml-export-for-baselines.md` | References | developer | explanation | `docs/adr/0019-p6-xml-export-for-baselines.md` | keep |

### docs/adr/0020-ask-field-deterministic-grammar-no-llm.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | Context | developer | explanation | `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | keep |
| `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | Options considered | developer | explanation | `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | keep |
| `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | Decision | developer | explanation | `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | keep |
| `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | Consequences | developer | explanation | `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | keep |
| `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | Verification | developer | explanation | `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | keep |
| `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | References | developer | explanation | `docs/adr/0020-ask-field-deterministic-grammar-no-llm.md` | keep |

### docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | Context | developer | explanation | `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | keep |
| `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | Options considered | developer | explanation | `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | keep |
| `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | Decision | developer | explanation | `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | keep |
| `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | Consequences | developer | explanation | `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | keep |
| `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | Verification | developer | explanation | `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | keep |
| `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | References | developer | explanation | `docs/adr/0021-ask-lexicon-as-data-outside-repository-and-image.md` | keep |

### docs/adr/0022-power-bi-star-schema-export.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0022-power-bi-star-schema-export.md` | Context | developer | explanation | `docs/adr/0022-power-bi-star-schema-export.md` | keep |
| `docs/adr/0022-power-bi-star-schema-export.md` | Options considered | developer | explanation | `docs/adr/0022-power-bi-star-schema-export.md` | keep |
| `docs/adr/0022-power-bi-star-schema-export.md` | Decision | developer | explanation | `docs/adr/0022-power-bi-star-schema-export.md` | keep |
| `docs/adr/0022-power-bi-star-schema-export.md` | Consequences | developer | explanation | `docs/adr/0022-power-bi-star-schema-export.md` | keep |
| `docs/adr/0022-power-bi-star-schema-export.md` | Verification | developer | explanation | `docs/adr/0022-power-bi-star-schema-export.md` | keep |
| `docs/adr/0022-power-bi-star-schema-export.md` | References | developer | explanation | `docs/adr/0022-power-bi-star-schema-export.md` | keep |

### docs/adr/0023-csv-formula-injection-neutralised.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0023-csv-formula-injection-neutralised.md` | Context | developer | explanation | `docs/adr/0023-csv-formula-injection-neutralised.md` | keep |
| `docs/adr/0023-csv-formula-injection-neutralised.md` | Options considered | developer | explanation | `docs/adr/0023-csv-formula-injection-neutralised.md` | keep |
| `docs/adr/0023-csv-formula-injection-neutralised.md` | Decision | developer | explanation | `docs/adr/0023-csv-formula-injection-neutralised.md` | keep |
| `docs/adr/0023-csv-formula-injection-neutralised.md` | Consequences | developer | explanation | `docs/adr/0023-csv-formula-injection-neutralised.md` | keep |
| `docs/adr/0023-csv-formula-injection-neutralised.md` | Verification | developer | explanation | `docs/adr/0023-csv-formula-injection-neutralised.md` | keep |
| `docs/adr/0023-csv-formula-injection-neutralised.md` | References | developer | explanation | `docs/adr/0023-csv-formula-injection-neutralised.md` | keep |

### docs/adr/0024-local-first-hardened-container.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0024-local-first-hardened-container.md` | Context | developer | explanation | `docs/adr/0024-local-first-hardened-container.md` | keep |
| `docs/adr/0024-local-first-hardened-container.md` | Options considered | developer | explanation | `docs/adr/0024-local-first-hardened-container.md` | keep |
| `docs/adr/0024-local-first-hardened-container.md` | Decision | developer | explanation | `docs/adr/0024-local-first-hardened-container.md` | keep |
| `docs/adr/0024-local-first-hardened-container.md` | Consequences | developer | explanation | `docs/adr/0024-local-first-hardened-container.md` | keep |
| `docs/adr/0024-local-first-hardened-container.md` | Verification | developer | explanation | `docs/adr/0024-local-first-hardened-container.md` | keep |
| `docs/adr/0024-local-first-hardened-container.md` | References | developer | explanation | `docs/adr/0024-local-first-hardened-container.md` | keep |

### docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | Context | developer | explanation | `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | keep |
| `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | Options considered | developer | explanation | `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | keep |
| `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | Decision | developer | explanation | `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | keep |
| `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | Consequences | developer | explanation | `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | keep |
| `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | Verification | developer | explanation | `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | keep |
| `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | References | developer | explanation | `docs/adr/0025-remote-access-tailscale-funnel-and-caddy.md` | keep |

### docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | Context | developer | explanation | `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | keep |
| `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | Options considered | developer | explanation | `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | keep |
| `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | Decision | developer | explanation | `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | keep |
| `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | Consequences | developer | explanation | `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | keep |
| `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | Verification | developer | explanation | `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | keep |
| `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | References | developer | explanation | `docs/adr/0026-pinned-supply-chain-lockfile-digests-shas.md` | keep |

### docs/adr/0027-publish-only-tested-commits-with-provenance.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | Context | developer | explanation | `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | keep |
| `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | Options considered | developer | explanation | `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | keep |
| `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | Decision | developer | explanation | `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | keep |
| `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | Consequences | developer | explanation | `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | keep |
| `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | Verification | developer | explanation | `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | keep |
| `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | References | developer | explanation | `docs/adr/0027-publish-only-tested-commits-with-provenance.md` | keep |

### docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | Context | developer | explanation | `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | keep |
| `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | Options considered | developer | explanation | `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | keep |
| `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | Decision | developer | explanation | `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | keep |
| `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | Consequences | developer | explanation | `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | keep |
| `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | Verification | developer | explanation | `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | keep |
| `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | References | developer | explanation | `docs/adr/0028-security-scanning-trivy-codeql-scorecard-audit.md` | keep |

### docs/adr/0029-typed-folder-read-under-one-root.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0029-typed-folder-read-under-one-root.md` | Context | developer | explanation | `docs/adr/0029-typed-folder-read-under-one-root.md` | keep |
| `docs/adr/0029-typed-folder-read-under-one-root.md` | Options considered | developer | explanation | `docs/adr/0029-typed-folder-read-under-one-root.md` | keep |
| `docs/adr/0029-typed-folder-read-under-one-root.md` | Decision | developer | explanation | `docs/adr/0029-typed-folder-read-under-one-root.md` | keep |
| `docs/adr/0029-typed-folder-read-under-one-root.md` | Consequences | developer | explanation | `docs/adr/0029-typed-folder-read-under-one-root.md` | keep |
| `docs/adr/0029-typed-folder-read-under-one-root.md` | Verification | developer | explanation | `docs/adr/0029-typed-folder-read-under-one-root.md` | keep |
| `docs/adr/0029-typed-folder-read-under-one-root.md` | References | developer | explanation | `docs/adr/0029-typed-folder-read-under-one-root.md` | keep |

### docs/adr/0030-accessible-self-contained-ui.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0030-accessible-self-contained-ui.md` | Context | developer | explanation | `docs/adr/0030-accessible-self-contained-ui.md` | keep |
| `docs/adr/0030-accessible-self-contained-ui.md` | Options considered | developer | explanation | `docs/adr/0030-accessible-self-contained-ui.md` | keep |
| `docs/adr/0030-accessible-self-contained-ui.md` | Decision | developer | explanation | `docs/adr/0030-accessible-self-contained-ui.md` | keep |
| `docs/adr/0030-accessible-self-contained-ui.md` | Consequences | developer | explanation | `docs/adr/0030-accessible-self-contained-ui.md` | keep |
| `docs/adr/0030-accessible-self-contained-ui.md` | Verification | developer | explanation | `docs/adr/0030-accessible-self-contained-ui.md` | keep |
| `docs/adr/0030-accessible-self-contained-ui.md` | References | developer | explanation | `docs/adr/0030-accessible-self-contained-ui.md` | keep |

### docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | Context | developer | explanation | `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | keep |
| `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | Options considered | developer | explanation | `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | keep |
| `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | Decision | developer | explanation | `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | keep |
| `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | Consequences | developer | explanation | `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | keep |
| `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | Verification | developer | explanation | `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | keep |
| `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | Evidence for the behaviours this record relies on | developer | explanation | `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | keep |
| `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | The app verifies the ID token (2026-12-24) | developer | explanation | `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | keep |
| `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | Gaps after this record (ASVS 5.0.0, Level 2) | developer | explanation | `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | keep |
| `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | References | developer | explanation | `docs/adr/0031-per-reader-passkeys-pocket-id-oauth2-proxy.md` | keep |

### docs/adr/0032-archive-with-project-key-and-movement-journal.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | Context | developer | explanation | `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | keep |
| `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | Options considered | developer | explanation | `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | keep |
| `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | Decision | developer | explanation | `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | keep |
| `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | Consequences | developer | explanation | `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | keep |
| `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | Verification | developer | explanation | `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | keep |
| `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | References | developer | explanation | `docs/adr/0032-archive-with-project-key-and-movement-journal.md` | keep |

### docs/adr/0033-slip-by-activity-code.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0033-slip-by-activity-code.md` | Context | developer | explanation | `docs/adr/0033-slip-by-activity-code.md` | keep |
| `docs/adr/0033-slip-by-activity-code.md` | Options considered | developer | explanation | `docs/adr/0033-slip-by-activity-code.md` | keep |
| `docs/adr/0033-slip-by-activity-code.md` | Decision | developer | explanation | `docs/adr/0033-slip-by-activity-code.md` | keep |
| `docs/adr/0033-slip-by-activity-code.md` | Consequences | developer | explanation | `docs/adr/0033-slip-by-activity-code.md` | keep |
| `docs/adr/0033-slip-by-activity-code.md` | Verification | developer | explanation | `docs/adr/0033-slip-by-activity-code.md` | keep |
| `docs/adr/0033-slip-by-activity-code.md` | References | developer | explanation | `docs/adr/0033-slip-by-activity-code.md` | keep |

### docs/adr/0034-report-as-layout-plus-figures.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0034-report-as-layout-plus-figures.md` | Context | developer | explanation | `docs/adr/0034-report-as-layout-plus-figures.md` | keep |
| `docs/adr/0034-report-as-layout-plus-figures.md` | Options considered | developer | explanation | `docs/adr/0034-report-as-layout-plus-figures.md` | keep |
| `docs/adr/0034-report-as-layout-plus-figures.md` | Decision | developer | explanation | `docs/adr/0034-report-as-layout-plus-figures.md` | keep |
| `docs/adr/0034-report-as-layout-plus-figures.md` | Consequences | developer | explanation | `docs/adr/0034-report-as-layout-plus-figures.md` | keep |
| `docs/adr/0034-report-as-layout-plus-figures.md` | Verification | developer | explanation | `docs/adr/0034-report-as-layout-plus-figures.md` | keep |

### docs/adr/0035-dalux-exports-read-from-files-with-calamine.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | Context | developer | explanation | `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | keep |
| `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | Options considered | developer | explanation | `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | keep |
| `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | Decision | developer | explanation | `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | keep |
| `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | Consequences | developer | explanation | `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | keep |
| `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | Verification | developer | explanation | `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | keep |
| `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | References | developer | explanation | `docs/adr/0035-dalux-exports-read-from-files-with-calamine.md` | keep |

### docs/adr/0036-dalux-items-linked-by-room-and-lot-codes.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0036-dalux-items-linked-by-room-and-lot-codes.md` | Context | developer | explanation | `docs/adr/0036-dalux-items-linked-by-room-and-lot-codes.md` | keep |
| `docs/adr/0036-dalux-items-linked-by-room-and-lot-codes.md` | Options considered | developer | explanation | `docs/adr/0036-dalux-items-linked-by-room-and-lot-codes.md` | keep |
| `docs/adr/0036-dalux-items-linked-by-room-and-lot-codes.md` | Decision | developer | explanation | `docs/adr/0036-dalux-items-linked-by-room-and-lot-codes.md` | keep |
| `docs/adr/0036-dalux-items-linked-by-room-and-lot-codes.md` | Consequences | developer | explanation | `docs/adr/0036-dalux-items-linked-by-room-and-lot-codes.md` | keep |

### docs/adr/0037-dalux-alerts-on-the-latest-update-only.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0037-dalux-alerts-on-the-latest-update-only.md` | Context | developer | explanation | `docs/adr/0037-dalux-alerts-on-the-latest-update-only.md` | keep |
| `docs/adr/0037-dalux-alerts-on-the-latest-update-only.md` | Decision | developer | explanation | `docs/adr/0037-dalux-alerts-on-the-latest-update-only.md` | keep |
| `docs/adr/0037-dalux-alerts-on-the-latest-update-only.md` | Options considered | developer | explanation | `docs/adr/0037-dalux-alerts-on-the-latest-update-only.md` | keep |
| `docs/adr/0037-dalux-alerts-on-the-latest-update-only.md` | Consequences | developer | explanation | `docs/adr/0037-dalux-alerts-on-the-latest-update-only.md` | keep |

### docs/adr/0038-full-page-as-a-native-dialog-shared-script-parts.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0038-full-page-as-a-native-dialog-shared-script-parts.md` | Context | developer | explanation | `docs/adr/0038-full-page-as-a-native-dialog-shared-script-parts.md` | keep |
| `docs/adr/0038-full-page-as-a-native-dialog-shared-script-parts.md` | Decision | developer | explanation | `docs/adr/0038-full-page-as-a-native-dialog-shared-script-parts.md` | keep |
| `docs/adr/0038-full-page-as-a-native-dialog-shared-script-parts.md` | Options considered | developer | explanation | `docs/adr/0038-full-page-as-a-native-dialog-shared-script-parts.md` | keep |
| `docs/adr/0038-full-page-as-a-native-dialog-shared-script-parts.md` | Consequences | developer | explanation | `docs/adr/0038-full-page-as-a-native-dialog-shared-script-parts.md` | keep |

### docs/adr/0039-each-update-on-its-own-baseline.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0039-each-update-on-its-own-baseline.md` | Context | developer | explanation | `docs/adr/0039-each-update-on-its-own-baseline.md` | keep |
| `docs/adr/0039-each-update-on-its-own-baseline.md` | Options considered | developer | explanation | `docs/adr/0039-each-update-on-its-own-baseline.md` | keep |
| `docs/adr/0039-each-update-on-its-own-baseline.md` | Decision | developer | explanation | `docs/adr/0039-each-update-on-its-own-baseline.md` | keep |
| `docs/adr/0039-each-update-on-its-own-baseline.md` | Consequences | developer | explanation | `docs/adr/0039-each-update-on-its-own-baseline.md` | keep |
| `docs/adr/0039-each-update-on-its-own-baseline.md` | Verification | developer | explanation | `docs/adr/0039-each-update-on-its-own-baseline.md` | keep |

### docs/adr/0040-one-menu-of-six-sections-in-the-sidebar.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0040-one-menu-of-six-sections-in-the-sidebar.md` | Context | developer | explanation | `docs/adr/0040-one-menu-of-six-sections-in-the-sidebar.md` | keep |
| `docs/adr/0040-one-menu-of-six-sections-in-the-sidebar.md` | Decision | developer | explanation | `docs/adr/0040-one-menu-of-six-sections-in-the-sidebar.md` | keep |
| `docs/adr/0040-one-menu-of-six-sections-in-the-sidebar.md` | Options considered | developer | explanation | `docs/adr/0040-one-menu-of-six-sections-in-the-sidebar.md` | keep |
| `docs/adr/0040-one-menu-of-six-sections-in-the-sidebar.md` | Consequences | developer | explanation | `docs/adr/0040-one-menu-of-six-sections-in-the-sidebar.md` | keep |
| `docs/adr/0040-one-menu-of-six-sections-in-the-sidebar.md` | Verification | developer | explanation | `docs/adr/0040-one-menu-of-six-sections-in-the-sidebar.md` | keep |

### docs/adr/0041-earned-schedule-min-max-on-p6-data.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | Context | developer | explanation | `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | keep |
| `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | Options considered | developer | explanation | `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | keep |
| `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | Decision | developer | explanation | `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | keep |
| `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | Verification | developer | explanation | `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | keep |
| `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | Consequences | developer | explanation | `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | keep |
| `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | References | developer | explanation | `docs/adr/0041-earned-schedule-min-max-on-p6-data.md` | keep |

### docs/adr/0042-ask-proposes-filters-the-reader-picks.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0042-ask-proposes-filters-the-reader-picks.md` | Context | developer | explanation | `docs/adr/0042-ask-proposes-filters-the-reader-picks.md` | keep |
| `docs/adr/0042-ask-proposes-filters-the-reader-picks.md` | Options considered | developer | explanation | `docs/adr/0042-ask-proposes-filters-the-reader-picks.md` | keep |
| `docs/adr/0042-ask-proposes-filters-the-reader-picks.md` | Decision | developer | explanation | `docs/adr/0042-ask-proposes-filters-the-reader-picks.md` | keep |
| `docs/adr/0042-ask-proposes-filters-the-reader-picks.md` | Consequences | developer | explanation | `docs/adr/0042-ask-proposes-filters-the-reader-picks.md` | keep |
| `docs/adr/0042-ask-proposes-filters-the-reader-picks.md` | Verification | developer | explanation | `docs/adr/0042-ask-proposes-filters-the-reader-picks.md` | keep |

### docs/adr/0043-page-texts-in-analysis-readings.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0043-page-texts-in-analysis-readings.md` | Context | developer | explanation | `docs/adr/0043-page-texts-in-analysis-readings.md` | keep |
| `docs/adr/0043-page-texts-in-analysis-readings.md` | Options considered | developer | explanation | `docs/adr/0043-page-texts-in-analysis-readings.md` | keep |
| `docs/adr/0043-page-texts-in-analysis-readings.md` | Decision | developer | explanation | `docs/adr/0043-page-texts-in-analysis-readings.md` | keep |
| `docs/adr/0043-page-texts-in-analysis-readings.md` | Verification | developer | explanation | `docs/adr/0043-page-texts-in-analysis-readings.md` | keep |
| `docs/adr/0043-page-texts-in-analysis-readings.md` | Consequences | developer | explanation | `docs/adr/0043-page-texts-in-analysis-readings.md` | keep |
| `docs/adr/0043-page-texts-in-analysis-readings.md` | References | developer | explanation | `docs/adr/0043-page-texts-in-analysis-readings.md` | keep |

### docs/adr/0044-card-help-and-section-captions-in-readings.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `docs/adr/0044-card-help-and-section-captions-in-readings.md` | Context | developer | explanation | `docs/adr/0044-card-help-and-section-captions-in-readings.md` | keep |
| `docs/adr/0044-card-help-and-section-captions-in-readings.md` | Options considered | developer | explanation | `docs/adr/0044-card-help-and-section-captions-in-readings.md` | keep |
| `docs/adr/0044-card-help-and-section-captions-in-readings.md` | Decision | developer | explanation | `docs/adr/0044-card-help-and-section-captions-in-readings.md` | keep |
| `docs/adr/0044-card-help-and-section-captions-in-readings.md` | Verification | developer | explanation | `docs/adr/0044-card-help-and-section-captions-in-readings.md` | keep |
| `docs/adr/0044-card-help-and-section-captions-in-readings.md` | Consequences | developer | explanation | `docs/adr/0044-card-help-and-section-captions-in-readings.md` | keep |
| `docs/adr/0044-card-help-and-section-captions-in-readings.md` | References | developer | explanation | `docs/adr/0044-card-help-and-section-captions-in-readings.md` | keep |

### docs/adr/0045-logs-sent-to-a-second-machine.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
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
| `src/xerscope/sheets/P6/P6-01.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-01.md` | keep |
| `src/xerscope/sheets/P6/P6-01.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-01.md` | keep |
| `src/xerscope/sheets/P6/P6-01.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-01.md` | keep |
| `src/xerscope/sheets/P6/P6-01.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-01.md` | keep |
| `src/xerscope/sheets/P6/P6-01.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-01.md` | keep |
| `src/xerscope/sheets/P6/P6-01.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-01.md` | keep |

### src/xerscope/sheets/P6/P6-02.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-02.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-02.md` | keep |
| `src/xerscope/sheets/P6/P6-02.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-02.md` | keep |
| `src/xerscope/sheets/P6/P6-02.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-02.md` | keep |
| `src/xerscope/sheets/P6/P6-02.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-02.md` | keep |
| `src/xerscope/sheets/P6/P6-02.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-02.md` | keep |
| `src/xerscope/sheets/P6/P6-02.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-02.md` | keep |

### src/xerscope/sheets/P6/P6-03.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-03.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-03.md` | keep |
| `src/xerscope/sheets/P6/P6-03.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-03.md` | keep |
| `src/xerscope/sheets/P6/P6-03.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-03.md` | keep |
| `src/xerscope/sheets/P6/P6-03.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-03.md` | keep |
| `src/xerscope/sheets/P6/P6-03.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-03.md` | keep |
| `src/xerscope/sheets/P6/P6-03.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-03.md` | keep |

### src/xerscope/sheets/P6/P6-04.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-04.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-04.md` | keep |
| `src/xerscope/sheets/P6/P6-04.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-04.md` | keep |
| `src/xerscope/sheets/P6/P6-04.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-04.md` | keep |
| `src/xerscope/sheets/P6/P6-04.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-04.md` | keep |
| `src/xerscope/sheets/P6/P6-04.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-04.md` | keep |
| `src/xerscope/sheets/P6/P6-04.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-04.md` | keep |

### src/xerscope/sheets/P6/P6-05.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-05.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-05.md` | keep |
| `src/xerscope/sheets/P6/P6-05.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-05.md` | keep |
| `src/xerscope/sheets/P6/P6-05.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-05.md` | keep |
| `src/xerscope/sheets/P6/P6-05.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-05.md` | keep |
| `src/xerscope/sheets/P6/P6-05.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-05.md` | keep |
| `src/xerscope/sheets/P6/P6-05.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-05.md` | keep |

### src/xerscope/sheets/P6/P6-06.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-06.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-06.md` | keep |
| `src/xerscope/sheets/P6/P6-06.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-06.md` | keep |
| `src/xerscope/sheets/P6/P6-06.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-06.md` | keep |
| `src/xerscope/sheets/P6/P6-06.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-06.md` | keep |
| `src/xerscope/sheets/P6/P6-06.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-06.md` | keep |
| `src/xerscope/sheets/P6/P6-06.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-06.md` | keep |

### src/xerscope/sheets/P6/P6-07.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-07.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-07.md` | keep |
| `src/xerscope/sheets/P6/P6-07.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-07.md` | keep |
| `src/xerscope/sheets/P6/P6-07.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-07.md` | keep |
| `src/xerscope/sheets/P6/P6-07.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-07.md` | keep |
| `src/xerscope/sheets/P6/P6-07.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-07.md` | keep |
| `src/xerscope/sheets/P6/P6-07.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-07.md` | keep |

### src/xerscope/sheets/P6/P6-08.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-08.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-08.md` | keep |
| `src/xerscope/sheets/P6/P6-08.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-08.md` | keep |
| `src/xerscope/sheets/P6/P6-08.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-08.md` | keep |
| `src/xerscope/sheets/P6/P6-08.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-08.md` | keep |
| `src/xerscope/sheets/P6/P6-08.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-08.md` | keep |
| `src/xerscope/sheets/P6/P6-08.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-08.md` | keep |

### src/xerscope/sheets/P6/P6-09.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-09.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-09.md` | keep |
| `src/xerscope/sheets/P6/P6-09.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-09.md` | keep |
| `src/xerscope/sheets/P6/P6-09.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-09.md` | keep |
| `src/xerscope/sheets/P6/P6-09.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-09.md` | keep |
| `src/xerscope/sheets/P6/P6-09.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-09.md` | keep |
| `src/xerscope/sheets/P6/P6-09.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-09.md` | keep |

### src/xerscope/sheets/P6/P6-10a.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-10a.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-10a.md` | keep |
| `src/xerscope/sheets/P6/P6-10a.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-10a.md` | keep |
| `src/xerscope/sheets/P6/P6-10a.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-10a.md` | keep |
| `src/xerscope/sheets/P6/P6-10a.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-10a.md` | keep |
| `src/xerscope/sheets/P6/P6-10a.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-10a.md` | keep |
| `src/xerscope/sheets/P6/P6-10a.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-10a.md` | keep |

### src/xerscope/sheets/P6/P6-10b.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-10b.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-10b.md` | keep |
| `src/xerscope/sheets/P6/P6-10b.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-10b.md` | keep |
| `src/xerscope/sheets/P6/P6-10b.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-10b.md` | keep |
| `src/xerscope/sheets/P6/P6-10b.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-10b.md` | keep |
| `src/xerscope/sheets/P6/P6-10b.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-10b.md` | keep |
| `src/xerscope/sheets/P6/P6-10b.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-10b.md` | keep |

### src/xerscope/sheets/P6/P6-11.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-11.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-11.md` | keep |
| `src/xerscope/sheets/P6/P6-11.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-11.md` | keep |
| `src/xerscope/sheets/P6/P6-11.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-11.md` | keep |
| `src/xerscope/sheets/P6/P6-11.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-11.md` | keep |
| `src/xerscope/sheets/P6/P6-11.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-11.md` | keep |
| `src/xerscope/sheets/P6/P6-11.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-11.md` | keep |

### src/xerscope/sheets/P6/P6-12.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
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
| `src/xerscope/sheets/P6/P6-13.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-13.md` | keep |
| `src/xerscope/sheets/P6/P6-13.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-13.md` | keep |
| `src/xerscope/sheets/P6/P6-13.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-13.md` | keep |
| `src/xerscope/sheets/P6/P6-13.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-13.md` | keep |
| `src/xerscope/sheets/P6/P6-13.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-13.md` | keep |
| `src/xerscope/sheets/P6/P6-13.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-13.md` | keep |

### src/xerscope/sheets/P6/P6-14.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-14.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-14.md` | keep |
| `src/xerscope/sheets/P6/P6-14.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-14.md` | keep |
| `src/xerscope/sheets/P6/P6-14.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-14.md` | keep |
| `src/xerscope/sheets/P6/P6-14.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-14.md` | keep |
| `src/xerscope/sheets/P6/P6-14.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-14.md` | keep |
| `src/xerscope/sheets/P6/P6-14.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-14.md` | keep |

### src/xerscope/sheets/P6/P6-15.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-15.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-15.md` | keep |
| `src/xerscope/sheets/P6/P6-15.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-15.md` | keep |
| `src/xerscope/sheets/P6/P6-15.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-15.md` | keep |
| `src/xerscope/sheets/P6/P6-15.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-15.md` | keep |
| `src/xerscope/sheets/P6/P6-15.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-15.md` | keep |
| `src/xerscope/sheets/P6/P6-15.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-15.md` | keep |

### src/xerscope/sheets/P6/P6-16.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-16.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-16.md` | keep |
| `src/xerscope/sheets/P6/P6-16.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-16.md` | keep |
| `src/xerscope/sheets/P6/P6-16.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-16.md` | keep |
| `src/xerscope/sheets/P6/P6-16.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-16.md` | keep |
| `src/xerscope/sheets/P6/P6-16.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-16.md` | keep |
| `src/xerscope/sheets/P6/P6-16.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-16.md` | keep |

### src/xerscope/sheets/P6/P6-17.md

| File | Section | Reader | Kind | New file | Action |
|---|---|---|---|---|---|
| `src/xerscope/sheets/P6/P6-17.md` | Population (denominator) | planner | reference | `src/xerscope/sheets/P6/P6-17.md` | keep |
| `src/xerscope/sheets/P6/P6-17.md` | Counted (numerator) | planner | reference | `src/xerscope/sheets/P6/P6-17.md` | keep |
| `src/xerscope/sheets/P6/P6-17.md` | Source | planner | reference | `src/xerscope/sheets/P6/P6-17.md` | keep |
| `src/xerscope/sheets/P6/P6-17.md` | Example | planner | reference | `src/xerscope/sheets/P6/P6-17.md` | keep |
| `src/xerscope/sheets/P6/P6-17.md` | Change it | planner | reference | `src/xerscope/sheets/P6/P6-17.md` | keep |
| `src/xerscope/sheets/P6/P6-17.md` | Tests | planner | reference | `src/xerscope/sheets/P6/P6-17.md` | keep |
