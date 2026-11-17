# Docs index

Read these in order to get caught up:

1. [../CLAUDE.md](../CLAUDE.md): the purpose of the repo and the rules every agent follows.
2. [project.md](project.md): what heartline is, who it is for, and its scope.
3. [architecture.md](architecture.md): how heartline is built: research findings, schema, storage, engines, tests, privacy. Written by T001 and binding for later workers.
4. [backlog.md](backlog.md): what's done, what's next.
5. [worklog.md](worklog.md): the chronological log of every run, with failures and reasons.
6. [decisions.md](decisions.md): decisions and rejected options.
7. [hackatime-tracking.md](hackatime-tracking.md): how Claude Code time reaches Hackatime. This shapes how the whole run is organized.
8. [scheduling.md](scheduling.md): how workers are launched, logged and recovered.

Ground truth for the dataset:
- `runs.jsonl` has one start line and one end line per agent run (UTC times, claude and wakatime-cli versions, session id).
- `runs/<run_id>.json` is the raw headless output of each run.
