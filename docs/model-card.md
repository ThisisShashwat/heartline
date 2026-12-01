# Model card: the detector baseline

**The baseline is trained on invented data and is a placeholder.** Its training sessions come from `heartline synth`, three profiles (`human`, `autonomous`, `prompted`) that were written by the people who wrote the features, so a high score on them measures how well two generators can be told apart by features chosen with those generators in view. It says nothing about real people or real autonomous runs, and every output of `heartline detect` says so in the same words: *A baseline trained on invented data: a placeholder, not a detector of real behaviour.*

## What it is

Two small models, both fitted by `heartline detect fit` and stored as a JSON file (`heartline.model/1`, `scoring/model.py`):

- a **logistic regression** (L2, balanced class weights, features standardised on the training sessions), and
- a **decision tree** (depth 3, balanced, a leaf holds at least five groups' worth of sessions).

Each tells one label, `autonomous` by default, from every other label in the table (`human`, `human-prompted`, ...) and gives a session a probability of it. A file is read as JSON and never executed; scoring one session is a few multiplications in pure Python (`heartline.scoring`), so a model somebody sends can be read by eye, explained (`heartline detect explain`) and run (`heartline detect score`) with no scikit-learn.

The commands are in [cli.md](cli.md); what a session and each feature are is in [features.md](features.md). [detector-runbook.md](detector-runbook.md) says how to run all of this on real labelled data when there is some.

## Intended use

- **A reference and a harness check.** It is the simplest thing that can be evaluated honestly, so that a later model has a number to beat and the evaluation, the splits and the checks have something to run on.
- **A reader's aid for one subject's sessions:** which sessions look more like the autonomous profile than the rest, and which features moved that, as one more piece of evidence beside the flags ([flags.md](flags.md)).

## Uses it must not have

- Withholding, reducing or reviewing pay on its score.
- Ranking or comparing people.
- Any decision about a person. Flags are evidence for a human reviewer, not verdicts, and a model's probability is weaker evidence than a flag: the flag shows what was seen, the probability shows only that a weighted sum of 25 numbers is high (for the logistic model; the tree's shows which rule a session fell under).
- A claim about real behaviour from a score on this model, before it has been fitted and evaluated on real labelled sessions (below) and the checks have passed.

## The features it reads and leaves out

It reads every feature of the registry ([features.md](features.md)) except the ones in `heartline.detect.models.EXCLUDED`, each left out for a stated reason (`--features all` puts them back, and the checks below show what that does):

- **the four time-of-day features** (`start_hour_local`, `night_share`, `start_weekday_local` and `active_hours_fraction`): time of day is a proxy for where a person lives, and a detector that keys on night hours flags students in other time zones;
- **`prompt_count` and `first_prompt_offset_s`**: a worker launched with one prompt has a count of 1 and its prompt in the first heartbeat by construction;
- **the four line and token sums** (`ai_line_changes_sum`, `human_line_changes_sum`, `ai_input_tokens_sum`, `ai_output_tokens_sum`): a worker's own setup fixes what is reported;
- **the five source features** (`lag_min_s`, `lag_median_s`, `live_heartbeat_share`, `live_prompt_share` and `editor_field_share`, added in phase 3): they say which tool sent the rows, and a person prompting the same tool looks the same.<!-- internal:start --> T115 decided to leave them out after scoring the real account's sessions with models fitted on the invented cohort, with and without them ([signals.md](signals.md), "The detector on real sessions"): a model that reads them scores the account's ordinary Claude Code work as more autonomous and tells the agent fleet from it less well, because on invented data the profiles differ in how their rows arrive by construction and the real tool does not.<!-- internal:end --> `--features all` puts them back, and the **source features** check prints what they would add on any table;
<!-- internal:start -->
- **`agent_sessions`** (added in phase 3): per session at 900 s it counts the workers an scheduler relaunched in a row, which is how this agent fleet launches them, and the autonomous side of the labelled data is this agent fleet.
<!-- internal:end -->

It reads two of the three Claude-session features of phase 3, **`prompts_per_credited_hour` and `prompts_per_agent_session`**: how often someone prompts is behaviour and not setup. Per session at 900 s they join every Claude session that shares the hours, so a Claude session's own rate (what the `sparse_prompts` flag reads) is not the same number, and the table below the evaluation shows the score with and without them.

It never reads an identity column (`subject`, `run_id`, `ai_session`, `wakatime_cli`, a session id or an absolute time): the loader, `fit_model` and `evaluate` refuse a table that lists one.

## Evaluation on the synthetic cohort

The numbers below are the pooled held-out sessions of 4 folds of whole subjects (seed 0) over the test cohort: twelve synthetic subjects, four of each profile, three days each, 121 sessions. Each fold refits the model on its training subjects only, medians and standardisation included; sessions are scored with the pure Python `score` that a shipped file is run with; the threshold behind the balanced accuracy comes from the training sessions. A test regenerates this block and fails when it differs (`tests/detect/test_card.py`).

<!-- evaluation:start -->
| model | sessions | ROC AUC | PR AUC | balanced accuracy | Brier |
|---|---|---|---|---|---|
| logistic | 121 | 1.000 | 1.000 | 0.991 | 0.000 |
| tree | 121 | 0.471 | 0.425 | 0.500 | 0.250 |

| logistic model on | sessions | ROC AUC | PR AUC | balanced accuracy | Brier |
|---|---|---|---|---|---|
| the default set (25 features) | 121 | 1.000 | 1.000 | 0.991 | 0.000 |
| without the 2 prompt rates | 121 | 1.000 | 1.000 | 0.991 | 0.000 |
| with the 5 source features | 121 | 1.000 | 1.000 | 0.991 | 0.000 |
| the 5 source features alone | 121 | 1.000 | 1.000 | 0.981 | 0.002 |
| the 2 prompt rates alone | 121 | 1.000 | 1.000 | 0.991 | 0.013 |

| check | result | what it found |
|---|---|---|
| label shuffle | pass | real ROC AUC 1.000; 20 shuffles of the subject labels: mean 0.408 (from 0.118 to 0.785), 0 of them at or above the real one. Near a half (within 0.117). |
| group overlap | pass | 12 groups, each in one test set and never in its own evaluation set |
| construction features | pass | ROC AUC 1.000 with the 7 features the launch fixes and 1.000 without: adding them raises it by +0.000. |
| time of day | pass | ROC AUC 1.000 with the 4 features of the hours of the day and 1.000 without: adding them raises it by +0.000. |
| source features | pass | ROC AUC 1.000 with the 5 features that say which tool sent the rows and 1.000 without: adding them raises it by +0.000. |
| identity columns | pass | none of the 25 features is a subject, a run, a session or a time |
| time shift | pass | 121 sessions recomputed 28 days later: every feature the model reads is equal. |
<!-- evaluation:end -->

How to read it:

- **The profiles were written knowing the features, so a high score measures the generators.** An ROC AUC of 1 and a Brier score of 0 for the logistic model mean that two generators differ in some of the numbers the features were made from, which they were built to. It is the ceiling of a harness check and not a result.
- **The second table is every phase 3 decision scored with and without, and it shows nothing, by construction.** The five source features alone and the two prompt rates alone each separate the three profiles perfectly (ROC AUC 1.000), and adding or removing either group moves no number, because the profiles carry the fields they read on purpose (a Claude Code plugin's rows arrive a minute or more late, an editor's within seconds, and the autonomous profile prompts rarely: [synthetic.md](synthetic.md)). The invented cohort cannot tell a source feature that carries the tool from one that carries behaviour<!-- internal:start -->; the real account can, and that is what decided it ([signals.md](signals.md), "The detector on real sessions")<!-- internal:end -->.
- **The tree is a stump here and scores at chance (a little under, 0.471).** Twelve subjects give a minimum leaf of about fifty sessions, so a depth 3 tree cannot split more than once or twice and what it learns does not carry to a held-out subject. The logistic model is the baseline; a tree needs many more groups.
- **The label shuffle is weak at this size.** With four subjects of each label, dealing the labels out again gives AUCs from 0.118 to 0.785 and a mean of 0.408, so the check allows 0.117 around a half; its allowance is three standard errors of the shuffled mean or 0.05, whichever is larger, and falls towards 0.05 as more groups narrow the spread. It still says that none of the 20 shuffled tables reached the real score and that the pipeline does not score a half by looking at its test labels (a test makes a pipeline that does and the check fails it).
- **The three ablations pass**: adding the seven launch-fixed features, the four hours-of-the-day features or the five source features to the default set changes the ROC AUC by 0.000, because the default set already separates the profiles. On a real table a gain above 0.05 is a `fail` and means the score leans on how a worker was launched, on the clock or on which tool sent the rows.
- **All seven checks pass** on the cohort (the block above, which the card test regenerates). On real labelled data a `fail` is the finding and the runbook says what each one means.
- **The time shift passes at four whole weeks.** At an hour, `credited_s_wakapi` and `credit_ratio_wakapi` move (Wakapi cuts a duration at local midnight), which `tests/detect/test_checks.py` pins.

## What the checks cannot see

- A feature that is a copy of the label under an ordinary name scores perfectly on every check, because the shuffle moves the label and not the copy. The importance table of `heartline detect evaluate` (one feature carrying everything) is where it shows.
- Few groups. With fewer than about five groups of a label every number is an anecdote, whatever the checks say; the evaluation refuses fewer groups than folds.
- Labels. A score is only as good as the labels it was fitted against: if the autonomous label is a launch setting and not a behaviour, the model learns the setting.

<!-- internal:start -->
## What a score on real data means

The models above have never seen a real session. [signals.md](signals.md) ("Scored", T116) gives them the author's own account, aggregates only: the default set's probability is 0.5 or more on 71 percent of the autonomous agent fleet's Claude sessions (31), on 10 percent of the account's other Claude Code sessions (77) and on 27 percent of its editor sessions at 900 s (115); with the five source features read it is 77, 34 and 22 percent. What those shares are and are not:

- **They are not a false positive rate.** There is no labelled human or prompted-by-hand data: the rest of the account is unlabelled, so 10 percent is an upper bound on false alarms only if all of that work is honest, which nobody has checked. The 27 percent of editor sessions is on work a person typed, and the invented `human` profile has nothing like those hours-long sessions.
- **They are one account and one agent fleet.** `heartline` is one scheduler, one prompt template and one machine, and it is the data the defaults of phase 3 were read from. Nothing says the model generalises to another agent fleet or another person.
- **The "prompted like a human" side is invented.** The `prompted` profile was written by the people who wrote the features; what the model does on a person who prompts Claude Code by hand is unmeasured.
- **The source features identify the tool, and a model that reads them says so**: alone they score the agent fleet and the other Claude Code work alike (100 and 84 to 88 percent at 0.5) and almost no editor session (4 percent), and added to the default set they raise the share of ordinary Claude Code work called autonomous from 10 to 34 percent for 6 points more of the agent fleet. This is why they are left out of the default set.
- **The levels are not calibrated.** "71 percent at 0.5" is not "71 percent recall": the cohort is a third autonomous by construction and the model is balanced by class weights.

So a score on real data reads "how much this session looks like the agent fleet to a model that learned two generators", and the checks of the evaluation cannot say more because they were asked of the invented cohort. It is a place to look, never evidence that anyone was absent.
<!-- internal:end -->

## Known failure modes

- **Time zones.** The default set leaves out the four time-of-day features for a reason, but the Wakapi credit it does read (`credited_s_wakapi`, `credit_ratio_wakapi`) is cut at local midnight, so it moves with `--tz` and with where a session falls against midnight (the one-hour shift of the checks shows it).
- **A plugin that throttles.** What a heartbeat is depends on the editor plugin (how often it sends, whether it sends while idle); two plugins on the same behaviour give different gaps, and a model fitted on one reads the other as a different kind of worker.
- **Short sessions.** A session of a few heartbeats has most features missing (`NULL`); a missing value is read as the training median with an indicator column, so a short session scores near the middle whatever it was.
- **A cohort of agents.** The autonomous side of the real data is one account's workers, launched the same way; a model that learns that account, its machine and its prompts has learned the account. Grouping by run does not remove it, and the label shuffle at the subject level cannot see it.
- **Whatever the profiles omit.** Real people take breaks, change projects, review diffs and answer messages in ways the generators do not.

## What real labelled data it needs

[detector-runbook.md](detector-runbook.md) has the steps. In short: sessions from real people, labelled by something the person did not control, from many people and runs (20 groups of each label is a floor that is a judgment and not a measurement: the shuffle's allowance narrows with more groups and the folds need at least as many groups of each label as there are folds), with the "AI prompted like a human" side collected by a setup that differs from the autonomous one in the behaviour and in nothing else. Until then the answer to "can it detect autonomous AI time?" is that nobody has measured, which the status sentence says.
