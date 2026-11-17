# heartline

A forensics toolkit for WakaTime-compatible heartbeat data. It is for the people who review hours (The team reviewers and anyone running Hackatime or Wakapi) and the people building models on that data.

## Why
Hours are paid for, and the duration that gets credited depends on opaque server rules. These include Hackatime's 120-second gap cap, WakaTime's 15-minute timeout and how AI-coding heartbeats are generated. Reviewers have no good way to see what a person's time actually looked like, or why two tools disagree about it. heartline makes that visible and reproducible.

## Scope (milestones, refined by the first worker in architecture.md)
1. **Ingest.** Read Hackatime and WakaTime export formats and wakatime-cli offline queues. Normalize them into one schema and store them locally.
2. **Duration engines.** Reproduce the Hackatime and WakaTime duration rules exactly, with a configurable timeout, and explain any differences between them.
3. **Sessions.** Reconstruct sessions, gaps and streaks. Break time down by project, language, category and editor.
4. **Claude Code transcript bridge.** Predict which heartbeats a transcript should produce, so under-counting can be explained. Join the results with `runs.jsonl` ground-truth labels.
5. **Features.** Extract per-session features for an AI-autonomy detector (prompt cadence, tool cadence, gap distributions, edit sizes, write ratio, entity switching, time-of-day profile). Export them to Parquet.
6. **Flags.** Add rule-based, explainable heuristics that a reviewer can read. They are not verdicts.
7. **Interfaces.** A CLI for everything, plus a local web dashboard with a zoomable timeline.
8. **Privacy.** Redact and hash file paths and project names before data is shared.
9. **Ship.** Package installable with uv/pip, plus a docs site, CI config, release notes and a synthetic data generator for tests and demos.

## Non-goals
- Calling Hackatime with anyone's API key. heartline works on exports and local files.
- Deciding misreporting. It surfaces evidence and humans decide.
