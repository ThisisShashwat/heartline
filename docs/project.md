# heartline

An open-source toolkit for understanding and auditing WakaTime-compatible coding time (Hackatime, WakaTime, Wakapi): reproduce how each server credits time, rebuild sessions, explain gaps, compare people or projects, and see how much of the time was driven by an AI coding agent. It is for anyone who reads time logs: a team lead, a freelancer's client, someone running a Hackatime or Wakapi server, or you looking at your own hours.

## Why
Coding time is reported in hours, and the duration that gets credited depends on opaque server rules. These include Hackatime's 120-second gap cap, WakaTime's 15-minute timeout and how AI-coding heartbeats are generated. Someone who reads a total has no good way to see what a person's time actually looked like, or why two tools disagree about it. heartline makes that visible and reproducible.

## Scope
1. **Ingest.** Read Hackatime and WakaTime export formats and wakatime-cli offline queues. Normalize them into one schema and store them locally.
2. **Duration engines.** Reproduce the Hackatime and WakaTime duration rules exactly, with a configurable timeout, and explain any differences between them.
3. **Sessions.** Reconstruct sessions, gaps and streaks. Break time down by project, language, category and editor.
4. **Claude Code transcript bridge.** Predict which heartbeats a transcript should produce, so under-counting can be explained. Compare the prediction with a log of the runs of an agent (`heartline runs`).
5. **Features.** Extract per-session features for an agent-session classifier (prompt cadence, tool cadence, gap distributions, edit sizes, write ratio, entity switching, time-of-day profile). Export them to Parquet.
6. **Flags.** Add rule-based, explainable heuristics that a person can read. They are patterns with innocent explanations, not verdicts.
7. **Interfaces.** A CLI for everything, plus a local web dashboard with a zoomable timeline.
8. **Privacy.** Redact and hash file paths and project names before data is shared.
9. **Ship.** Package installable with uv/pip, plus a docs site, CI config, release notes and a synthetic data generator for tests and demos.

## Non-goals
- Calling Hackatime with anyone's API key. heartline works on exports and local files.
- Judging anyone. It surfaces evidence and the people who read it decide.

heartline was built with Claude Code.
