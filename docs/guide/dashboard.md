# The dashboard and the API

`heartline serve` starts a local web server over the database. It serves two things: a **dashboard**
that shows what the commands print, with a timeline you can zoom, and the **HTTP API** the dashboard
reads. Everything here is read-only: the database is opened read-only, so nothing in a browser can
change it.

## Start it

```text
$ heartline serve
```

It prints `serving heartline.duckdb at http://127.0.0.1:8000` and runs until you press Ctrl+C. Open that
address in a browser. `--port N` picks another port and `--db FILE` another database. When something
else already listens on the port (8000 is the default of many other development servers), `serve`
says `error: port 8000 is in use on 127.0.0.1, pass --port with another number` and does not start.

**It listens on this machine only.** `--host 0.0.0.0`, or any address other machines can reach, works
but prints a warning, because the server has no login and shows the raw heartbeats: project names, file
paths and times. Do not put it on a network you do not trust. The dashboard is only there when the
package has a build of it ([Install](install.md#the-dashboard-needs-a-build)); without one `serve`
says so and serves the API alone.

## What the dashboard shows

- **The overview.** Pick a subject. You see how many heartbeats it has and over which dates, what each
  engine credits next to its trust label ([What the engines credit](durations.md)), one column for each
  calendar day, and the split of the credit by project, language, category, editor or operating system.
  Days are read in your browser's time zone.
- **The timeline**, under the days. Sessions are bands, heartbeats are ticks and **gaps inside a
  session that are longer than the engine's timeout** are orange blocks (a pause between two sessions is
  the end of one, so it is not drawn). Drag or use the wheel to zoom; a window with too many heartbeats
  to draw one by one comes back as a strip that is darker where there are more. Everything on the chart
  is also in a table under it.
- **A session's detail.** Click a session band, or press **Details** on its row in the table. You get
  its metrics, its **flags with the innocent explanation beside the evidence**, and its **features**
  with their definitions ([Flags](flags.md), [Features for a classifier](features.md)). The flags come
  in the report's two groups, "Signs that nobody was attending" and "What produced these heartbeats"
  (the tool that sent the rows, which a person using the same tool shows too), and each flag says what
  it counts in (a heartbeat, a session, a Claude session or a day) and what to look at next. The
  **Cohort** view has the same groups under "Where each flag found evidence".
- **Runs.** The second view compares predicted Claude Code heartbeats with what the server recorded,
  run by run. It needs saved runs and two subjects, and has only been tried on synthetic ones.
- **The keyboard.** The first Tab stop is a link that skips to the view. Every control shows a ring
  when it has the keyboard, a table that is wider than the screen can be scrolled with the arrow
  keys once it has focus, and pressing **Details** moves the keyboard to the session's heading. The
  days of the credited-time chart are one stop: the left and right arrows, Home and End move between
  them, and one Tab leaves the chart. The
  dashboard is checked with axe against WCAG 2.2 level A and AA in both colour schemes
  ([web.md](../web.md) "Accessibility").

## The API

The dashboard is one client of the API, and you can be another. These are ordinary requests to the
server started above:

```text
$ curl http://127.0.0.1:8000/api/subjects
```

returns every subject with its heartbeat count and first and last time:

```text
$ curl "http://127.0.0.1:8000/api/durations?subject=demo&engine=hackatime"
```

returns what `heartline durations` prints, as JSON. The other endpoints are `/api/health`,
`/api/summary`, `/api/heartbeats`, `/api/sessions`, `/api/features`, `/api/flags`, `/api/runs` and
`/api/runs/validation`. Times are epoch seconds. The API refuses a parameter it does not have with a
422, so a misspelt one is never silently dropped.

`/docs` is an interactive page where you can try every endpoint, and `/openapi.json` is the machine
readable description of them. [web.md](../web.md) has each endpoint and its parameters, with examples.

Next: [many subjects at once](cohort.md), or [the command reference](../cli.md).
