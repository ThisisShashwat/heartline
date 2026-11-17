-- Dedupe key (architecture.md section 3, rule 5). `parts` is the list of key fields as text.
-- NULL and the empty string both become one NUL marker. The model strips NUL from every string,
-- so a real value can never equal the marker. Parts are joined with the unit separator (chr(31))
-- and the key is the md5 hex of the result. Which fields make up the key is decided by
-- KEY_COLUMNS in store/insert.py, not here.

CREATE MACRO dedupe_key(parts) AS
    md5(array_to_string(list_transform(parts, lambda p: coalesce(nullif(p, ''), chr(0))), chr(31)));
