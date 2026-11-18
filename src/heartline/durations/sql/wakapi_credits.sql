-- Wakapi's `getLive` as a credit table (architecture.md sections 2 and 7.2).
-- Ported from `DurationService.getLive` in services/duration.go, with the grouping of
-- `NewDurationFromHeartbeat`, `HashInclude` and `Hashed` in models/duration.go and the exclusion
-- `ExcludeFromDurations` in models/heartbeat.go, all of Wakapi at commit
-- 5db74df7136c592c6bdaa9be3978bc6ec8d0e41d. Copyright (c) 2016, MIT License
-- (vendor-src/wakapi/LICENSE). tests/durations/test_wakapi.py holds this query to a literal
-- Python port of the Go loop on every generated input.
--
-- Why it is a query and not a loop. In `getLive` the duration being extended ends exactly where
-- the previous heartbeat was (`latest.Time + latest.Duration`), starts on the previous heartbeat's
-- local day, and has the previous heartbeat's group hash, because only heartbeats of one hash and
-- one day join it. So each heartbeat's outcome depends on the one before it and nothing else:
--   gap = time - previous time, and it is measured only inside one local day (across midnight
--   `dur` is 0). A gap below the timeout, strictly, is added to the duration being extended, which
--   belongs to the previous heartbeat. A new duration starts when the gap is not below the timeout,
--   when the hash differs, or when the day differs. A new duration starts at the current
--   heartbeat, so the gap at a hash change is still credited to the old duration.
-- `owner_seq` is that previous heartbeat (the first heartbeat owns itself), and group columns are
-- the owner's values, so per-group totals add up to the total.
--
-- The hash covers project, language, editor, operating system, machine, category, AI model,
-- branch and the file extension (the last one or two dot-separated parts of the file name, as
-- `NewDurationFromHeartbeat` cuts it). Not the entity (`WithEntityIgnored`, as for any request
-- without a project-details filter) and not the user (one subject). Wakapi's strings are empty
-- where heartline's are NULL, so the two are the same here. Ties in `time` are ordered by `seq`.
--
-- Filled in by str.format (so the braces in this comment are doubled): {{scoped}} is a SELECT over
-- the subject's heartbeats, narrowed by scope and window, {{group_values}}, {{groups}} and
-- {{timeout}} as in hackatime_credits.sql, {{zone}} the time zone as a SQL string and
-- {{owner_groups}} each group column read from the previous heartbeat, each with a comma.

WITH kept AS (
    SELECT
        *,
        string_split(regexp_extract(coalesce(entity, ''), '[^/\\]*$'), '.') AS parts
    FROM ({scoped})
    WHERE NOT (coalesce(type, '') = 'app' AND coalesce(category, '') = 'ai coding')
),
facts AS (
    SELECT
        {group_values}
        seq,
        time,
        CAST(date_trunc('day', to_timestamp(time) AT TIME ZONE {zone}) AS DATE) AS local_day,
        [
            coalesce(project, ''),
            coalesce(language, ''),
            coalesce(editor, ''),
            coalesce(operating_system, ''),
            coalesce(machine, ''),
            coalesce(category, ''),
            coalesce(ai_model, ''),
            coalesce(branch, ''),
            coalesce(array_to_string(list_slice(parts, greatest(len(parts) - 1, 2), len(parts)), '.'), '')
        ] AS duration_key
    FROM kept
),
paired AS (
    SELECT
        {owner_groups}
        seq,
        coalesce(lag(seq) OVER ordered, seq) AS owner_seq,
        lag(seq) OVER ordered AS prev_seq,
        time,
        time - lag(time) OVER ordered AS gap_s,
        local_day = lag(local_day) OVER ordered AS same_day,
        duration_key = lag(duration_key) OVER ordered AS same_key
    FROM facts
    WINDOW ordered AS (ORDER BY time, seq)
)
SELECT
    {groups}
    seq,
    owner_seq,
    prev_seq,
    time,
    gap_s,
    CASE WHEN same_day AND gap_s < {timeout} THEN gap_s ELSE 0.0 END AS credit_s,
    CASE
        WHEN gap_s IS NULL THEN 'first'
        WHEN NOT same_day THEN 'split'
        WHEN gap_s >= {timeout} THEN 'dropped'
        WHEN NOT same_key THEN 'split'
        ELSE 'joined'
    END AS outcome
FROM paired
