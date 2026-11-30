# Detector runbook: running the baseline on real labelled data

For the day there is real data with real labels. Until then the baseline has only been evaluated on invented sessions, the [model card](model-card.md) says what that is worth, and nothing here has been run on a real labelled set. Everything below uses commands that exist ([cli.md](cli.md)); what a real run will show is not known, and every step says what to write down.

## What counts as labelled data

A session needs a label that the person did not control and that says how the time was spent, not how the machine was set up:

- **`autonomous`**: time from a worker that ran by itself. The repository's own runs are this side (`runs.jsonl` is the ground truth, one start line and one end line per run).
- **`human-prompted`** (any name, as long as it is not `autonomous`): time from a person using an AI the way people do, collected by a setup that differs from the autonomous one in the behaviour and in nothing else (the same editor plugin, the same machine kind, the same project kinds). If the two sides differ in the plugin, the model learns the plugin.
- **`human`**: time without an AI, from a source that did not choose the label by looking at the time.

The label belongs to the group, never to a session picked afterwards: a run or a subject is autonomous or it is not, and a group whose sessions carry two labels is refused.

## Steps

1. **Import each export into a subject of its own**, one subject per person or per setup, with the label in the subject's imported file header or in a CSV with the header `subject,label`:

   ```text
   heartline import export-a.zip --subject person-a
   heartline import export-b.zip --subject person-b
   ```

   Keep real exports outside the repository: it never commits one ([privacy.md](privacy.md)).

2. **Runs, when the label is by run window** (one account, many runs, as with this repository): load the run windows and export the features inside them, which labels each session with its run:

   ```text
   heartline privacy init
   heartline runs load runs.jsonl
   heartline features export sessions.parquet --runs --subject me
   ```

   The export is redacted by default, with the salt `privacy init` made (the subject and the run ids become pseudonyms and the times are shifted); a pseudonymised run id is still a group, which a test of the loader checks, so the redacted file is the one to keep and share. `--raw` writes the identifiers and is for your own machine.

3. **Evaluate, whole groups at a time.** From a runs table, with a group per run (`--group run_id` is the default when the table has one), or from the database with a group per subject:

   ```text
   heartline detect evaluate sessions.parquet --folds 5 --out evaluation.md
   heartline detect evaluate --db people.duckdb --labels labels.csv --folds 5 --out evaluation.md
   ```

   The folds cannot be more than the groups of the label with the fewest, and the command says so. `--model tree` is for many groups (the model card's tree was a stump on twelve), and `--no-importance` skips the slowest part on a big table.

4. **Read the checks before the numbers.** Every `fail` is something to look at before trusting any score above it:

   - *label shuffle*: the mean of the shuffled AUCs is not near a half, so something other than the link between behaviour and label is getting a score. Stop and find it.
   - *construction features* or *time of day*: the score rises by more than 0.05 when they are added, so a model that reads them is leaning on how a worker was launched or on the clock. Compare the default set with `--features all`.
   - *source features*: the score rises by more than 0.05 when the features that say which tool sent the rows (how late they arrived, whether an editor filled in a field) are added to the default set, so the two labels differ by tool, and a model that read them would learn the tool and not the behaviour. The default set leaves them out for this reason; do not put them back (`--features all`) to chase a better score.
   - *time shift*: a feature the model reads moves when the same behaviour happens four weeks later, so it has the date in it.
   - *group overlap* and *identity columns* do not appear as results: they stop the evaluation with an error.

5. **Then the numbers.** Write down the groups per label first (the report opens with them), then the pooled ROC AUC and PR AUC, the balanced accuracy at the training threshold, the Brier score and the reliability table. A balanced accuracy near a half with a high AUC means the threshold from the training groups does not carry to new ones, which is a finding about the groups and not about the model.

6. **Look at what carries it.** The importance table says which feature, shuffled among the held-out sessions, costs the most AUC. One feature carrying nearly everything is the signature of a copy of the label, a setup difference or a very good feature; the checks cannot tell these apart, so look at the feature's definition in [features.md](features.md) and at its values by label.

7. **Fit and read, only if it holds up:**

   ```text
   heartline detect fit sessions.parquet --out model.json
   heartline detect explain model.json
   heartline detect score model.json --subject person-a --limit 20
   ```

   The model file is JSON with a status sentence and what it was trained on. `score` names what moved each session's probability; it is not a finding about the person, and the model card lists the uses it must not have.

## What a score on real data means

A score from the baseline, or from a model fitted on a table you made, is a probability that a session looks like the sessions labelled `autonomous` to a model that only knows those sessions. The [model card](model-card.md) has the numbers of the one real account the baseline was scored on (T116) and what they cannot show. Before quoting a share of sessions "scored as autonomous", write down:

- **Who labelled the rest.** A share of unlabelled sessions is an upper bound on false alarms only if all of them are honest; a share of sessions somebody labelled human is a false positive rate, of those people.
- **How many groups and how many accounts.** One account and one agent fleet is an anecdote about that agent fleet, whatever the share.
- **Which tool sent the rows.** If the two labels differ by tool, a model that reads how the rows arrived and whether an editor spoke (`--features all`) will separate them and has learned the tool. The *source features* check says how much it adds; the default set leaves them out.
- **That the level is not calibrated.** Balanced class weights and the proportion of each label in the table move it. Read the distribution of the scores, not one cut.

`scripts/real_separation.py --cohort` shows the shape of this on a real account (units scored by models fitted on a cohort the account was never part of: a table of AUCs and a table of shares and percentiles).

## What to write down for every surprise

The number of groups and sessions per label, the folds and seed, which checks passed, failed or were skipped, and the sentence of each `fail`; the top five of the importance table; anything about the data that could make the two sides differ other than behaviour (plugin, editor, machine, time zone, project kind). Add a synthetic table that reproduces each surprise to `tests/` before changing the code, as [reviewing.md](reviewing.md) does for a surprise in an export.

## What this cannot tell you

It cannot tell you that a person's time is autonomous: a probability for a session is a weighted sum of numbers about gaps, edits and tools, and every innocent explanation of those numbers is a reason the score is high or low. It can tell you whether a model that sees only these numbers separates two labelled sets, on groups it was not fitted on, and whether the separation survives the checks. That is the whole claim.
