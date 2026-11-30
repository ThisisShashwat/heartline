-- Give the stored rows that have a `source_row_id` the dedupe key the importer now computes: the
-- row's id as a last part of the key (store/sql/insert_new.sql). A real Hackatime export cuts `time`
-- to whole seconds, so two heartbeats of one second with equal fields are two server rows that
-- differ only by their ids, and the old key merged them (764 of 109,790 rows in the first real
-- export). A row with no id keeps the key it had, so only the rows that have an id are touched.
-- The parts are `KEY_COLUMNS` in store/insert.py, in order, which a test holds this file to.

UPDATE heartbeats SET dedupe_key = dedupe_key(list_concat(
    [
        CAST(subject AS VARCHAR),
        CAST(time AS VARCHAR),
        CAST(entity AS VARCHAR),
        CAST(type AS VARCHAR),
        CAST(category AS VARCHAR),
        CAST(project AS VARCHAR),
        CAST(branch AS VARCHAR),
        CAST(language AS VARCHAR),
        CAST(editor AS VARCHAR),
        CAST(operating_system AS VARCHAR),
        CAST(machine AS VARCHAR),
        CAST(user_agent AS VARCHAR),
        CAST(is_write AS VARCHAR),
        CAST(lineno AS VARCHAR),
        CAST(lines AS VARCHAR),
        CAST(cursorpos AS VARCHAR),
        CAST(line_additions AS VARCHAR),
        CAST(line_deletions AS VARCHAR),
        CAST(project_root_count AS VARCHAR),
        array_to_string(dependencies, chr(30)),
        CAST(ai_model AS VARCHAR),
        CAST(ai_session AS VARCHAR),
        CAST(ai_subscription_plan AS VARCHAR),
        CAST(ai_input_tokens AS VARCHAR),
        CAST(ai_output_tokens AS VARCHAR),
        CAST(ai_cached_input_tokens AS VARCHAR),
        CAST(ai_prompt_length AS VARCHAR),
        CAST(ai_line_changes AS VARCHAR),
        CAST(human_line_changes AS VARCHAR)
    ],
    [source_row_id]
))
WHERE source_row_id IS NOT NULL;
