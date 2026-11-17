"""Named predicates that narrow the heartbeats an engine looks at (architecture.md section 7.2).

Each mirrors a Hackatime scope. The SQL is a fixed string chosen by name, never built from input.
`leaderboard_eligible` and `no_ai_coding` are not here yet: their predicates need a raw read of
the upstream code (backlog T016a).
"""

SCOPES = {
    "all": "TRUE",
    "coding_only": "category = 'coding'",
    "with_valid_timestamps": "time >= 0 AND time <= 253402300799",
}
