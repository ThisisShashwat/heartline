"""Named predicates that narrow the heartbeats an engine looks at (architecture.md section 7.2).

Each mirrors a Hackatime scope from `app/models/concerns/heartbeatable.rb` at commit
64955ee0023d0b95538f6d305b00cd0cd9188874 (Copyright (c) 2026 Hack Club, MIT License), except
`no_ai_coding`, which is from `app/controllers/api/v1/stats_controller.rb` at the same commit. The
SQL is a fixed string chosen by name, never built from input.
"""

# Hackatime's `with_valid_timestamps`. Its `duration_seconds` applies it first, under every scope.
VALID_TIMESTAMPS = "time >= 0 AND time <= 253402300799"

# `BROWSER_EDITORS` in heartbeatable.rb. tests/durations/test_scopes.py compares it with the file.
BROWSER_EDITORS = (
    "arc",
    "brave",
    "chrome",
    "chromium",
    "edge",
    "firefox",
    "floorp",
    "librewolf",
    "microsoft-edge",
    "opera",
    "opera-gx",
    "safari",
    "vivaldi",
    "waterfox",
    "zen",
)

_BROWSERS = ", ".join(f"'{editor}'" for editor in BROWSER_EDITORS)
# `excluding_browser_time`: a heartbeat with no editor is kept, the match is on the lowercased name.
EXCLUDING_BROWSER_TIME = f"editor IS NULL OR LOWER(editor) NOT IN ({_BROWSERS})"

# `leaderboard_eligible`: coding or AI coding, not browser time, not the `<<LAST_PROJECT>>`
# placeholder (a heartbeat with no project passes, `IS DISTINCT FROM`), and a valid timestamp.
LEADERBOARD_ELIGIBLE = (
    f"category IN ('coding', 'ai coding') AND ({EXCLUDING_BROWSER_TIME}) "
    f"AND project IS DISTINCT FROM '<<LAST_PROJECT>>' AND ({VALID_TIMESTAMPS})"
)

# What `daily_streaks_for_users` looks at. `where.not(category: "browsing")` is
# `category != 'browsing'`, which is NULL for a NULL category: no category does not count either.
STREAK_DAYS = f"category <> 'browsing' AND ({VALID_TIMESTAMPS})"
STREAK_DAYS_WITHOUT_BROWSERS = f"{STREAK_DAYS} AND ({EXCLUDING_BROWSER_TIME})"

# `no_ai_coding`, as `user_stats` applies it to a `total_seconds` request: `where.not(category:
# "ai coding")` before `duration_seconds`. That is `category != 'ai coding'`, which is NULL for a
# NULL category, so a heartbeat with no category is out too. The `boundary_aware` request and the
# `WakatimeService` summary take the option through other code (architecture.md 7.2).
NO_AI_CODING = "category <> 'ai coding'"

SCOPES = {
    "all": "TRUE",
    "coding_only": "category = 'coding'",
    "no_ai_coding": NO_AI_CODING,
    "with_valid_timestamps": VALID_TIMESTAMPS,
    "excluding_browser_time": EXCLUDING_BROWSER_TIME,
    "leaderboard_eligible": LEADERBOARD_ELIGIBLE,
    "streak_days": STREAK_DAYS,
    "streak_days_without_browsers": STREAK_DAYS_WITHOUT_BROWSERS,
}
