# Robustness: files somebody else wrote

heartline reads files it did not make: an export that was cut off by a download, a zip somebody put
a password on, a `heartline.toml` copied from a forum, a transcript with a line that is not JSON. This
page is the audit of every place the code reads such bytes or text, with the test that holds each one
and the property it holds. `tests/robustness/test_table.py` keeps it honest: a reader that is added
to the source without a row below fails that test, and so does a row that names a function or a test
that does not exist, or that says "property" with no Hypothesis test behind it.

## The contract

For any bytes, a reader does one of two things: it answers what it was made to read, or it raises an
error that is documented for it. It never raises anything else, and it never loses a row without
saying so.

- **A file of rows** (`import`, `verify`) ends in a summary or in an error of `IMPORT_ERRORS`
  (`ingest/runner.py`): an unknown format, an overlap, a container error, an error of the JSON parser,
  an unexpected end of a gzip or zip file, a deflate stream that does not decode or text that is not
  UTF-8. Every row it read is in the tables as the `imports` row says: inserted, a duplicate or
  rejected (`rows read = inserted + duplicates + rejected`), including for a file that failed part-way,
  whose `meta.error` says why.
- **A small file** (the user agents lookup, `heartline.toml`, the salt) raises a `ValueError` that
  names the file, or for the lookup its own `UserAgentFileError`.
- **A file whose lines are independent** (`runs.jsonl`, a transcript) skips what it cannot read and
  counts it.
- **Every command** turns the errors above into one line, `error: ...`, and exit status 1. A traceback
  is a bug (`tests/robustness/test_cli.py`). The line is the first line of the error's text, because
  the JSON parser quotes the text around its error under its message, and the error of a zip that
  needs a password says so in words.

## The table

Kinds: **property** means a Hypothesis test (default profile 100 examples, `ci` profile 200, and no
test here sets its own number, so the profile decides); **exhaustive** means a loop over every offset
or value; **example** means hand-picked cases only; **gap** means no test holds it. A row that is an
example or a gap names the follow-up in the backlog.

| Entry points | Reads | Tests | What holds | Kind | Follow-up |
|---|---|---|---|---|---|
| `heartline.ingest.container.open_dump` | the bytes of a plain, gzip or zip file | `tests/robustness/test_containers.py::test_a_zip_gives_its_one_json_member_or_the_documented_error`, `tests/robustness/test_containers.py::test_a_corrupted_archive_is_read_or_refused_with_a_documented_error`, `tests/robustness/test_containers.py::test_bytes_behind_a_magic_number_are_read_or_refused_with_a_documented_error`, `tests/robustness/test_containers.py::test_a_file_cut_at_every_byte_is_read_or_refused_with_a_documented_error` | the one JSON member's bytes, or an error of `IMPORT_ERRORS`; an encrypted member, a compression method Python lacks, a name that is not UTF-8 and a header that points outside the file are a `ContainerError` that says which | property | - |
| `heartline.ingest.stream.iter_items`, `heartline.ingest.stream.read_header` | JSON text, as a stream | `tests/robustness/test_detection.py::test_iter_items_and_read_header_raise_only_what_the_runner_documents`, `tests/ingest/test_stream.py::test_the_rows_do_not_depend_on_the_read_buffer_size` | an error of `IMPORT_ERRORS` and nothing else; the rows do not depend on the size of the read buffer | property | - |
| `heartline.ingest.detect.detect_format` | the first keys of a JSON file | `tests/robustness/test_detection.py::test_any_bytes_are_a_format_name_or_none`, `tests/robustness/test_detection.py::test_any_json_document_is_a_format_name_or_none`, `tests/robustness/test_detection.py::test_a_document_with_the_keys_of_a_format_cut_anywhere_is_a_name_or_none` | a format name or None, for any bytes, any JSON and a document with a format's keys cut anywhere | property | - |
| `heartline.ingest.rows.map_row`, `heartline.ingest.formats.hackatime_export.parse_row`, `heartline.ingest.formats.synthetic.parse_row`, `heartline.ingest.formats.hackatime_api.parse_row`, `heartline.ingest.formats.wakatime_dump.parse_row`, `heartline.ingest.formats.wakatime_cli.parse_row`, `heartline.ingest.formats.heartline_export.parse_row` | one row, as any JSON value | `tests/robustness/test_rows.py::test_parse_row_answers_a_heartbeat_or_a_reject_with_a_reason`, `tests/robustness/test_rows.py::test_a_reject_keeps_the_row_as_the_file_had_it`, `tests/robustness/test_rows.py::test_a_row_that_is_not_an_object_is_a_reject`, `tests/robustness/test_rows.py::test_map_row_names_a_key_it_does_not_know` | a `Heartbeat` or a `Rejected` with a reason and the row's index, for any JSON value, an object of the reader's own names with any values and one of the reader's own rows with a single field spoiled; the reject keeps the row as it was | property | - |
| `heartline.ingest.formats.hackatime_export.read`, `heartline.ingest.formats.synthetic.read`, `heartline.ingest.formats.hackatime_api.read`, `heartline.ingest.formats.wakatime_dump.read`, `heartline.ingest.formats.wakatime_cli.read`, `heartline.ingest.formats.heartline_export.read`, `heartline.ingest.formats.heartline_export.read_parquet` | a file's rows, in order | `tests/robustness/test_import.py::test_the_readers_see_every_cut`, `tests/robustness/test_import.py::test_a_file_of_rows_of_any_shape_is_accounted_for_row_by_row` | every JSON source cut at every byte offset gives rows and then, if anything, an error of `IMPORT_ERRORS`; a file of rows of any shape is a summary | property | - |
| `heartline.ingest.runner.import_file`, `heartline.store.imports.sha256_of_file` | any file | `tests/robustness/test_import.py::test_the_imports_of_every_source_cut_along_the_file_account_for_every_row`, `tests/robustness/test_import.py::test_the_imports_of_every_source_cut_at_every_byte_account_for_every_row`, `tests/robustness/test_import.py::test_a_fixture_with_bytes_changed_is_a_summary_or_a_documented_error`, `tests/robustness/test_import.py::test_an_integer_beyond_64_bits_is_a_documented_error_and_stores_nothing`, `tests/robustness/test_nesting.py::test_a_rejected_row_with_a_deep_value_is_stored_and_counted`, `tests/robustness/test_nesting.py::test_an_export_info_with_a_deep_value_is_kept_as_far_as_it_can_be` | a summary or an error of `IMPORT_ERRORS`; the `imports` row, the heartbeats and the rejects agree on every row read, also for a file that failed part-way; a value nested too deeply to store is noted and the import goes on | property | - |
| `heartline.ingest.formats.heartline_export.is_parquet`, `heartline.ingest.formats.heartline_export.parquet_time_range`, `heartline.ingest.formats.heartline_export.read_meta` | a Parquet export and the report beside it | `tests/robustness/test_import.py::test_a_parquet_export_with_a_byte_inverted_along_the_file_is_accounted_for`, `tests/robustness/test_import.py::test_a_parquet_export_with_each_byte_inverted_in_turn_is_accounted_for`, `tests/robustness/test_nesting.py::test_a_report_with_a_deep_value_is_no_reason_to_refuse_the_export` | a Parquet file with any byte inverted is a summary or an `ExportFileError`; a report that cannot be read is noted and no reason to refuse the file | exhaustive | - |
| `heartline.ingest.formats.wakatime_dump.load_user_agents` | the user agents lookup, in any container | `tests/robustness/test_files.py::test_any_json_document_is_a_lookup_or_the_documented_error`, `tests/robustness/test_files.py::test_any_bytes_are_a_lookup_or_an_error_the_commands_report`, `tests/robustness/test_nesting.py::test_a_user_agents_file_with_a_deep_value_is_the_documented_error` | a lookup or a `UserAgentFileError`, or an error of `IMPORT_ERRORS` for the container; a value nested very deep and an integer of 5,000 digits are `UserAgentFileError` | property | - |
| `heartline.flags.thresholds.load_thresholds` | `heartline.toml` | `tests/robustness/test_files.py::test_a_toml_file_of_the_right_names_and_any_values_is_thresholds_or_an_error_naming_it`, `tests/robustness/test_files.py::test_any_bytes_are_thresholds_or_an_error_naming_the_file`, `tests/robustness/test_nesting.py::test_a_config_file_with_a_deep_value_is_a_value_error_naming_the_file` | thresholds, or a `ValueError` that names the file, for any bytes (text that is not UTF-8 and a value nested very deep included) | property | - |
| `heartline.transcripts.runs.read_runs` | `runs.jsonl` | `tests/robustness/test_files.py::test_lines_of_runs_jsonl_with_any_values_are_runs_or_skipped`, `tests/robustness/test_files.py::test_any_bytes_are_a_runs_file`, `tests/transcripts/test_runs.py::test_no_file_content_makes_the_reader_raise`, `tests/robustness/test_nesting.py::test_a_line_of_runs_jsonl_with_a_deep_value_is_a_skipped_line` | runs and a count of the lines that gave nothing, for any bytes, any values in the fields and a line nested very deep; a run id is in the result once | property | - |
| `heartline.transcripts.claude.read_lines`, `heartline.transcripts.claude.parse_lines`, `heartline.transcripts.claude.read_transcript` | a Claude Code transcript | `tests/transcripts/test_claude.py::test_no_input_makes_the_reader_raise`, `tests/transcripts/test_claude.py::test_any_json_object_is_a_line_whatever_its_values`, `tests/transcripts/test_claude.py::test_any_json_value_that_is_not_an_object_is_malformed` | a line or a `Malformed` for each line of any bytes, never an error | property | - |
| `heartline.transcripts.claude.walk` | the names in a directory | `tests/robustness/test_transcripts.py::test_the_walk_finds_exactly_the_jsonl_files_once_each` | exactly the `*.jsonl` files under the root, once each, however deep and however named | property | - |
| `heartline.features.subject_labels.subject_labels` | a CSV of `subject,label` | `tests/robustness/test_files.py::test_any_bytes_are_labels_or_an_error_naming_the_file_or_the_line`, `tests/robustness/test_files.py::test_the_rows_a_spreadsheet_wrote_are_the_labels`, `tests/features/test_subject_labels.py::test_a_file_that_is_not_text_is_refused` | a label for every stored subject or a `ValueError` that names the file or the line, for any bytes (text that is not UTF-8, a quote that never closes and a folder included); what a spreadsheet writes reads back as it was written | property | - |
| `heartline.privacy.scan.load_file` | a `.json` or `.parquet` file, to be scanned | `tests/robustness/test_files.py::test_any_bytes_are_a_table_to_scan_or_a_value_error` | a table or a `ValueError` that names the file, so a file that cannot be read is never reported clean | property | - |
| `heartline.privacy.salt.read_salt` | the salt file | `tests/robustness/test_files.py::test_any_bytes_are_a_salt_or_a_value_error_naming_the_file` | a salt or a `ValueError` that names the file | property | - |
| `heartline.durations.verify.verify_file` | a listing or an export, and the totals inside it | `tests/robustness/test_verify.py::test_an_export_with_any_totals_is_a_verdict_or_an_error_the_command_reports`, `tests/robustness/test_verify.py::test_a_listing_with_any_header_is_a_verdict_or_an_error_the_command_reports` | a verdict, a `ValueError` or an error of `IMPORT_ERRORS`, for any value of the totals and the window | property | - |
| `heartline.ingest.useragent.derived_columns` | a user agent string from a row | `tests/ingest/test_useragent.py::test_arbitrary_text_never_raises`, `tests/robustness/test_rows.py::test_parse_row_answers_a_heartbeat_or_a_reject_with_a_reason` | editor, operating system and model, or nothing, for any text and any value in the field | property | - |
| `heartline.model.time.normalize_time` | a time as a number, a number as text or ISO 8601 | `tests/model/test_time.py::test_values_outside_every_band_are_rejected`, `tests/model/test_time.py::test_numeric_strings_equal_numbers`, `tests/robustness/test_rows.py::test_parse_row_answers_a_heartbeat_or_a_reject_with_a_reason` | epoch seconds or an `InvalidTime` with a reason | property | - |
| `heartline.report.markdown.render_markdown`, `heartline.report.html.render_html` | the text of the data, in every place the report shows it | `tests/robustness/test_report.py::test_whatever_the_names_are_the_markdown_has_the_headings_rows_and_lines_of_its_template`, `tests/robustness/test_report.py::test_any_text_in_the_report_renders_in_both_forms`, `tests/report/test_html.py::test_whatever_the_names_are_the_page_has_the_tags_and_attributes_of_its_template` | whatever the text is, the Markdown has the heading levels, table rows and lines of its template and the page has the tags and attributes of its template | property | - |
| `heartline.report.redact.scan_report` | the strings of a redacted report | `tests/robustness/test_report.py::test_a_stored_name_inside_any_scanned_string_stops_the_report`, `tests/robustness/test_report.py::test_a_string_with_no_name_in_it_does_not` | a stored name in any string the scan reads stops the report, and a string with no name in it does not | property | - |
| `heartline.detect.dataset.load_parquet` | a Parquet table of sessions, its metadata and its cells | `tests/robustness/test_detect.py::test_any_bytes_are_a_table_or_a_value_error`, `tests/robustness/test_detect.py::test_metadata_of_any_shape_is_a_table_or_a_value_error`, `tests/robustness/test_detect.py::test_a_list_of_features_that_is_not_the_tables_is_a_table_or_a_value_error`, `tests/robustness/test_detect.py::test_a_feature_column_of_any_cells_is_numbers_or_a_value_error` | a table or a `ValueError` that names the file, for any bytes, for a `features` entry of the metadata that is any JSON (not a list of features, repeating a name, a version that is not a whole number) and for a feature column of text, lists, structs and numbers out of range | property | - |
| `heartline.scoring.model.load` | a model file | `tests/robustness/test_detect.py::test_any_bytes_are_a_model_or_a_value_error`, `tests/robustness/test_detect.py::test_any_json_document_is_a_model_or_a_value_error`, `tests/robustness/test_detect.py::test_a_model_with_any_value_in_any_field_is_a_model_or_a_value_error`, `tests/scoring/test_model.py::test_loading_a_model_file_never_executes_anything` | a model or a `ValueError` that names the file, for any bytes and any JSON, and any value in any field of a valid model; the file is read as JSON text and nothing in it is run (a pickle that writes a file when unpickled writes none) | property | - |
| `heartline.web.app.create_app` | the query strings of the HTTP API | `tests/robustness/test_web.py::test_any_query_string_is_an_answer_or_a_client_error` | every endpoint that reads a subject answers below 500 for any value of any parameter it declares (the endpoints and parameters are read from the app's OpenAPI document, so a new one is fuzzed) | property | - |

## Not in the table, and why

- `heartline.store.migrate` reads the package's own SQL migrations, and the files of `files("heartline.…")`
  are the package's. They are not somebody else's bytes.
- Arguments typed by the person running a command (`--since`, `--tz`, `--engine`) are theirs, and a
  value that does not parse is a `BadParameter` or a `ValueError` the commands report.
- The HTTP API's query strings are in the table. Its answers are not input.

## What the audit found

Each of these was a traceback, found by a property or by an exhaustive loop, and fixed in the same
item. The tests above hold them.

1. **A corrupt gzip or zip.** A single changed byte in a gzip or zip file made `zlib.error`,
   `RuntimeError` (an encrypted member), `NotImplementedError` (a compression method or a zip version
   Python lacks), `OSError` (a header that points outside the file) or `UnicodeDecodeError` (a name that
   is not UTF-8) come out of `import_file`: a third of 3,000 random corruptions. The zip errors are a
   `ContainerError` that says what is wrong, and `zlib.error` and `UnicodeDecodeError` are in
   `IMPORT_ERRORS`.
2. **A value nested a thousand levels deep.** Python's JSON encoder and decoder, and `tomllib`, raise
   `RecursionError` at a depth a hostile file reaches in 10 kilobytes, and nothing caught it: the stored
   reject of a row, `imports.meta` (an `export_info`), a line of `runs.jsonl`, the report beside an
   export, the user agents file and `heartline.toml`. A reject or a meta that cannot be encoded is now
   stored as a note (`nested too deeply to keep`), the other three skip or note the file, and the two
   config readers raise their own error that names the file.
3. **`--user-agents` with a bad container** was a traceback (only `UserAgentFileError` was caught
   there).
4. **The JSON parser's message of three lines**, with a quote of the file under it, was printed whole.
   `error:` lines now keep its first line.
5. **`heartline.toml` that is not UTF-8** was a `ValueError` that did not name the file.
6. **A Parquet table whose `features` metadata is JSON of another shape** (run 031, written with
   the first version of the reader, so the property is a guard and not a find: with the shape check
   taken out `test_metadata_of_any_shape_is_a_table_or_a_value_error` fails at 200 examples). The
   reader checks the metadata (a list of objects with a text name and a whole-number version, each
   name once), a nesting too deep for the JSON decoder is a `ValueError` and so are cells that are
   not numbers, each naming the file.

## Names are shown as text

A name from the data (a project, a file, a language, a machine) reaches a person's terminal in a
table and a page or a Markdown file in the report, and a terminal obeys the control characters in
it: a project called `\x1b[2J` cleared the screen of whoever read the table, and one with `\x1b[5A`
could write over the rows above it, in a tool whose job is to show somebody else's hours to a reviewer
(found by importing such names; `--json` was always safe, JSON escapes them). Every name is
now shown with each control character, a tab included, as its escape (`\x1b`, `\t`) in the tables of
the commands (`plain()` in `commands/render.py`) and in the report's two renderings (`text()` in
`report/format.py`), and `tests/commands/test_control_characters.py` runs seven commands and both
report files over such names. **Not covered:** a character that reorders or hides text without being a
control (a right-to-left override, a zero-width space) is shown as it is, and a name in a place that
does not go through those two functions would not be escaped: the test is the guard for a new command.

## Known limits

- **ijson refuses an integer beyond plus or minus 2^63 - 1** ("integer overflow"), a lower limit of
  exactly -2^63 included. JSON allows any integer. No export has one (ids, counts and tokens fit), so
  the file is refused whole with the parser's error, an `IncompleteJSONError`, which is documented.
  `tests/robustness/test_import.py::test_an_integer_beyond_64_bits_is_a_documented_error_and_stores_nothing`
  pins it.
- **A file nested a hundred thousand levels deep is not refused quickly.** ijson builds the path of
  every event as one string, which is quadratic in the depth: a 200 kilobyte file of brackets took
  407 seconds and ended in a `MemoryError` (measured on the author's machine). At 20,000
  levels (40 kilobytes) the import takes a few seconds and ends well. The tests stop at 20,000. The
  guard that would refuse it, a depth count in front of ijson, is a follow-up, T074b: it costs a
  scan of every byte of every file, which is why it was measured and written down before anything was
  built.
- **An empty file is scanned clean** by `privacy scan`: it holds nothing that could leak.
- **A name of four letters or more** that is inside a flag's own sentence stops a redacted report
  (T072a, an optional item in the backlog). It is a false hit and not a missed one.

## How to add a reader

Add the function, then a row to the table above and a Hypothesis test for it, with the kinds of input
`tests/robustness/sources.py` makes (any JSON value, a reader's own row with one field spoiled), and
if it takes a file, a case in `tests/robustness/test_cli.py`. The table test names the function that
has no row.

The exhaustive imports of a file cut at every byte offset (and of the Parquet file with each byte
inverted in turn) are `slow` tests (`uv run pytest -m slow tests/robustness/test_import.py`). An
import that fails costs about 20 ms for a JSON file and about 100 ms for a Parquet one on the
author's machine, and there are about 42,000 offsets, so the pair takes the best part of an hour.
**Run 023 started it once on a shared machine and stopped it at its own 50 minute limit without a
result, so the exhaustive form has not been seen to pass to the end.** What has: the first four
fixtures in three containers at every byte, as a scratch script before the fixes (no error escaped
the then-documented ones during truncation), and the same imports at a stride of 37 bytes, with
both ends of each file tried byte by byte, which run by default (about 90 seconds) together with
every offset of every JSON source through the readers alone (about 10 seconds).
