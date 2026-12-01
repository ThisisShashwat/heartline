# Docs index

Read these in order to get caught up:

1. `CLAUDE.md` in the repository root: the purpose of the repo and the rules every agent follows.
2. [project.md](project.md): what heartline is, who it is for, and its scope.
3. [architecture.md](architecture.md): how heartline is built: research findings, schema, storage, engines, tests, privacy. Written by T001 and binding for later workers.
4. [formats.md](formats.md): each input format: container, layout, field mapping, rejects, quirks and what is unverified. A section is added by the item that writes the reader.
5. [durations.md](durations.md): the duration engines in plain words, with a worked example on a synthetic day (its command output is checked by a test). Written by T021.
6. [sessions.md](sessions.md): what a session is, what `heartline sessions` shows for each (credit per engine, ratio, writes, project and language mix), and why the threshold is 15 minutes, with output checked by a test. Written by T024.
7. [breakdown.md](breakdown.md): credited time split by project, language and so on, the two attributions (`group` and `owner`) and why they differ, with output checked by a test. Written by T025.
8. [gaps.md](gaps.md): the histogram of gaps between heartbeats, the longest ones, and how many each engine credits less than in full, with output checked by a test. Written by T027.
9. [backlog.md](backlog.md): what's done, what's next.
10. [worklog.md](worklog.md): the chronological log of every run, with failures and reasons.
11. [decisions.md](decisions.md): decisions and rejected options.
12. [hackatime-tracking.md](hackatime-tracking.md): how Claude Code time reaches Hackatime. This shapes how the whole run is organized.
13. [claude-parser-rules.md](claude-parser-rules.md): the rules by which a Claude Code transcript becomes heartbeats, traced to wakatime-cli and plugin code with line numbers, and what is unverified. The spec for the transcript predictor (T029 to T032). Written by T028.
14. [transcripts.md](transcripts.md): where the transcript bridge stands: the reader (what it walks, decodes and leaves out) and the synthetic fixture. Written by T029, extended by T030 to T032.
15. [features.md](features.md): every per-session feature with its exact definition and caveats, the columns that are not features, labels by run, the split by run and the leakage guards. The table in it is checked against the registry. Written by T040.
16. [flags.md](flags.md): what a flag is (evidence with the innocent explanations beside it, never a verdict), the registered flags with their parameters, and an example whose output is checked by a test. Written by T041.
17. [cli.md](cli.md): how the command line behaves: the four shared options (`--db`, `--subject`, `--tz`, `--json`), which value wins, what `--json` prints, error lines and exit status, with the table of which command takes which option checked against the command tree. Written by T045.
18. [web.md](web.md): `heartline serve` and the HTTP API under `/api`: what it listens on, the endpoints with examples checked by a test, how the app is built and tested, and the dashboard front end's toolchain (`web/`). Written by T046, extended by T047, T048, the runs validation endpoint, the session detail (`/api/features`, `session` on `/api/flags`), the runs view, the dashboard packaged into the wheel and served at `/` (T053), the demo build (T099) and "Accessibility" (T093: axe, the keyboard, the names).
19. [scheduling.md](scheduling.md): how workers are launched, logged and recovered.
20. [privacy.md](privacy.md): what leaves the machine when you export, what is pseudonymised, what stays identifying, how to share safely and what never to share, and how a report is redacted. Its tables, lists and examples are checked against the code by `tests/privacy/test_doc.py`. Written by T058, extended by T072 ("Reports").
21. [synthetic.md](synthetic.md): `heartline synth`, the synthetic data generator for tests and demos: how its files say they are not real data, the three profiles (`human`, `autonomous`, `prompted`), everything they assume and how their features differ. Held to the code by `tests/synth/test_doc.py` and `test_profiles.py`. Written by T059, extended by T060 and T114 ("When each heartbeat is stored": the arrival lag of an editor's rows and of an agent's).

22. [guide/index.md](guide/index.md): the user guide: install, import, durations, sessions, flags, features, privacy, the dashboard and the API, and many subjects at once (`guide/cohort.md`, T081). Every command in it is run by `tests/test_guide.py`, and where it shows output the test checks it. Written by T064.
23. [releasing.md](releasing.md): the release checklist, the steps only the author can take (the license, the repository's address, publishing) and the coverage gate. Written by T065. The changes of each version are in `CHANGELOG.md` in the repository root.

24. [phase2.md](phase2.md): **starts with "Phase 2 is done"** (run 035): what heartline does, how to run the demo, what was validated against the real export with numbers, and what stays open and why. Then the plan for milestones 10 to 14 (a reviewer report, hardening, cohort analysis, a detector baseline, interop and accessibility): who hits what first, what changed from the scheduler's proposal and why, the risks (each marked met or not) and the questions for the author. Written by run 019, closed by run 035. The items are in [backlog.md](backlog.md) from T067 on.

25. [transcript-check.md](transcript-check.md): the scheduler's first run of heartline on this repository's own transcripts (2026-11-20): the predicted Hackatime credit of each run, 82 percent of 21 hours, and how to read it. A prediction, not a comparison with observed data (that came in run 032: see item 29). Added by the scheduler; indexed by run 021.

26. [reviewing.md](reviewing.md): for the person who reviews hours and the person who holds a real export for the first time: which part of the report answers which question, the order to run `import`, `inspect rejects`, `report` and `verify` on a first export, what to write down for every surprise and how to add a synthetic fixture for it, and the T034b steps. Its commands are run by `tests/test_guide.py`. Written by T073, with the guide page [guide/report.md](guide/report.md).

27. [robustness.md](robustness.md): every place the code reads bytes or text that somebody else wrote, with the test that holds each and the property it holds (a corrupt zip, a value nested a thousand levels deep, a file cut at any byte), what the audit found and fixed, and the known limits. Its table is checked against the source and the tests by `tests/robustness/test_table.py`. Written by T074.

28. [cohort.md](cohort.md): the cohort table, one row per subject: its columns (the facts, each engine's total, the median and 90th percentile of every feature over the subject's sessions, and per flag the sessions with evidence and the credit inside them), what `active_days` counts, why no column combines two flags and why the table is raw. Its column tables are checked against the code by `tests/cohort/test_doc.py`. Written by T078, extended by T079, T080 and T080a (the `heartline cohort` commands, with three examples run by `tests/test_docs.py`) and T081 ("A folder of reports": `heartline report --all`, its file names and its index, redacted or not).

29. [export-check.md](export-check.md): the first run of heartline on a real Hackatime export (the author's own account, 2026-11-30), aggregates only: whether every row parses (0 rejects), what the synthetic fixtures got wrong and what was fixed, observed against predicted Hackatime credit per agent run of this repository (33.87 h against 33.92 h over 30 runs), the predictor's precision and recall, and what a reviewer sees in the `heartline` heartbeats. Written by run 032.

30. [model-card.md](model-card.md): the detector baseline: it is trained on invented data and is a placeholder, what it is and must not be used for, the features it reads and leaves out, its numbers on the synthetic cohort (a test regenerates them) with the label shuffle and the ablations beside them, what the checks cannot see and the known failure modes. Written by T089; the checks are `src/heartline/detect/checks.py` (T087).

31. [detector-runbook.md](detector-runbook.md): how to run `heartline detect evaluate` on real labelled data when there is some: what counts as a label, the steps from an export to an evaluation, how to read the checks first, what to write down for a surprise. Its commands are checked against the command tree. Written by T089.

32. [schemas.md](schemas.md): the `schema` string every JSON output and API answer starts with, the table of names (held to the registry by a test), `heartline schema`, and the compatibility rule: a new optional key keeps the major version, a removed, renamed or retyped key bumps it. Written by T091, with T090.

33. [demo.md](demo.md): the static demo: a dashboard, a sample report and this documentation over synthetic data, in one folder that opens from disk or from GitHub Pages. The data, the snapshot the dashboard reads in place of `/api`, how it is built, and what it cannot do. Written by T098, extended by T099 to T103 and T118a ("The public build": the copy for a public site, its pages, and the markers its build searches for).

34. [phase3.md](phase3.md): the plan for milestones 15 to 19 (catching unattended agent time, validating on the real account, a second detector, a reviewer workflow and a close-out), written in run 037. It opens with the job and the two things that cannot be shown (that honest AI-assisted work is not flagged, and any result on the data the defaults were read from), then what the real export says about each of the five signals the author named (three of them are tool fingerprints, not evidence of autonomy), what changed from the proposal, the rules (defaults argued from first principles, a written-down rule for keeping a flag, new features excluded until the retrain), the risks and the questions for the author. The items are in [backlog.md](backlog.md) from T104 on.

35. [signals.md](signals.md): what the real export says about each flag and feature of phase 3, aggregates only, one section per signal written by the item that built it: `heartline` beside the rest of the account, how the numbers were made and what they cannot show. Starts with "read this first": `heartline` is the data the defaults were read from. Written by T104, extended by milestones 15 and 16.

The documentation site is built from this folder with `uv run sphinx-build -W --keep-going -b html docs site` (T063, decisions.md). `index.md` is its home page and holds the table of contents; this file is the same list in reading order, for GitHub, and a test fails when a page is in neither.

Ground truth for the dataset:
- `runs.jsonl` has one start line and one end line per agent run (UTC times, claude and wakatime-cli versions, session id).
- `runs/<run_id>.json` is the raw headless output of each run.
