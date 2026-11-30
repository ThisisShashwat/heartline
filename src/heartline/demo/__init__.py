"""The static demo (backlog T098 to T103, docs/demo.md): a site that needs no server and holds
nothing real.

`database` makes the synthetic database, `snapshot` asks the dashboard's API every question the
dashboard can ask and keeps the answers, `report` makes the sample report and `site` builds the
whole folder. Everything in it comes from `heartline synth`; nothing is read from a real file.
"""
