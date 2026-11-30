/* The overview against a fake API with two made-up subjects.

   `demo`: 11 heartbeats, 2023-11-14 09:00 to 12:47 UTC (14:30 to 18:17 in Kolkata), all on one
   day. Hackatime credits 750 s of it and WakaTime 3,600 s. Split by project, Hackatime has `a`
   600 s over 7 heartbeats and no project 150 s over 4, WakaTime `a` 3,000 s and `b` 600 s.
   `other`: 3 heartbeats on the 14th and the 16th (2023-11-16 09:00 UTC, 14:30 in Kolkata), so the
   15th has no credit at all. Hackatime 90 s on the 14th and 30 s on the 16th. */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { engine, fakeApi, group, json } from "../testing";
import { type Focus, Overview } from "./Overview";

afterEach(cleanup);

const TZ = "Asia/Kolkata";

const SUBJECTS = [
  { subject: "demo", heartbeats: 11, first: 1699952400, last: 1699966050 },
  { subject: "other", heartbeats: 3, first: 1699952400, last: 1700125200 },
];

const DAYS: Record<string, Record<string, ReturnType<typeof group>[]>> = {
  demo: {
    hackatime: [group({ day: "2023-11-14" }, 750, 11)],
    wakatime: [group({ day: "2023-11-14" }, 3600, 11)],
  },
  other: {
    hackatime: [group({ day: "2023-11-14" }, 90, 2), group({ day: "2023-11-16" }, 30, 1)],
    wakatime: [group({ day: "2023-11-14" }, 90, 2), group({ day: "2023-11-16" }, 30, 1)],
  },
};

const SPLITS: Record<string, Record<string, ReturnType<typeof group>[]>> = {
  "demo project hackatime": { x: [group({ project: "a" }, 600, 7), group({ project: null }, 150, 4)] },
  "demo project wakatime": { x: [group({ project: "a" }, 3000, 7), group({ project: "b" }, 600, 4)] },
  "demo language hackatime": { x: [group({ language: "python" }, 700, 9)] },
  "other project hackatime": { x: [group({ project: "z" }, 120, 3)] },
};

const TOTALS: Record<string, number> = { hackatime: 750, wakatime: 3600 };

interface Options {
  /** Held until the test calls the function it returns, keyed by `<path> <subject or column>`. */
  gates?: Record<string, Promise<void>>;
  subjects?: unknown;
  summaryStatus?: number;
}

function server({ gates = {}, subjects = SUBJECTS, summaryStatus = 200 }: Options = {}) {
  const requests: { path: string; params: Record<string, string>; all: URLSearchParams }[] = [];
  const api = fakeApi(async (url) => {
    const params = url.searchParams;
    requests.push({ path: url.pathname, params: Object.fromEntries(params), all: params });
    const subject = params.get("subject") ?? "";
    if (url.pathname === "/api/subjects") return json({ subjects });
    if (url.pathname === "/api/summary") {
      await gates[`summary ${subject}`];
      if (summaryStatus !== 200) {
        return json({ detail: `no heartbeats for subject '${subject}'` }, summaryStatus);
      }
      const rejects = subject === "demo" ? 2 : 0;
      const found = SUBJECTS.find((s) => s.subject === subject);
      return json({ subject, heartbeats: found?.heartbeats, first: found?.first, last: found?.last, imports: 1, rejects, counts: {} });
    }
    const column = params.get("group_by");
    await gates[`durations ${column}`];
    const wanted = params.getAll("engine");
    const names = wanted.length > 0 ? wanted : ["hackatime", "wakatime"];
    const engines = names.map((name) => {
      const groups =
        column === "day" ? DAYS[subject]?.[name] : SPLITS[`${subject} ${column} ${name}`]?.["x"];
      return engine(name, groups ?? [], TOTALS[name] ?? 0);
    });
    return json({ subject, tz: params.get("tz"), engines });
  });
  return { api, requests };
}

const cells = (row: HTMLElement) =>
  Array.from(row.querySelectorAll("th, td")).map((cell) => cell.textContent);

async function region(name: string) {
  return within(await screen.findByRole("region", { name }));
}

describe("Overview for the first subject", () => {
  it("shows the summary, each engine's totals, the days and the split by project", async () => {
    const { api } = server();
    render(<Overview api={api} tz={TZ} />);

    expect(await screen.findByText("2023-11-14 14:30")).toBeTruthy();
    expect(screen.getByText("2023-11-14 18:17")).toBeTruthy();

    const engines = await region("Credited time by engine");
    expect(engines.getAllByRole("row").slice(1).map(cells)).toEqual([
      ["hackatime", "reference-sql", "2m 00s", "12m 30s", "0.21 h", "750", "3h 35m 00s"],
      ["wakatime", "reference-sql", "2m 00s", "1h 00m 00s", "1.00 h", "3,600", "3h 35m 00s"],
    ]);

    const days = await region("Credited time per day");
    expect(days.getByLabelText("Tue 14 Nov: 12m 30s, 11 heartbeats")).toBeTruthy();
    expect(days.getByText(/hackatime, days read in Asia\/Kolkata\. Longest day: Tue 14 Nov, 12m 30s\./)).toBeTruthy();

    const split = await region("Breakdown");
    expect(await split.findByText("10m 00s")).toBeTruthy();
    expect(split.getAllByRole("row").slice(1).map(cells)).toEqual([
      ["a", "10m 00s", "7", ""],
      ["(none)", "2m 30s", "4", ""],
    ]);
    expect(split.getByText("hackatime: hackatime groups do not add up.")).toBeTruthy();
  });

  it("asks for the summary, the days of every engine and the split of the engine shown", async () => {
    const { api, requests } = server();
    render(<Overview api={api} tz={TZ} />);
    await screen.findByText("10m 00s");
    expect(requests.map((r) => [r.path, r.all.toString()])).toEqual([
      ["/api/subjects", ""],
      ["/api/summary", "subject=demo"],
      ["/api/durations", "subject=demo&tz=Asia%2FKolkata&group_by=day"],
      ["/api/durations", "subject=demo&tz=Asia%2FKolkata&engine=hackatime&group_by=project"],
    ]);
  });
});

describe("the controls", () => {
  it("changing the subject shows the other subject, with the quiet day between its two days", async () => {
    const { api } = server();
    render(<Overview api={api} tz={TZ} />);
    await screen.findByText("2023-11-14 18:17");
    fireEvent.change(screen.getByLabelText("Subject"), { target: { value: "other" } });
    expect(await screen.findByLabelText("Wed 15 Nov: 0s, 0 heartbeats")).toBeTruthy();
    expect(screen.getByLabelText("Tue 14 Nov: 1m 30s, 2 heartbeats")).toBeTruthy();
    expect(screen.getByLabelText("Thu 16 Nov: 30s, 1 heartbeats")).toBeTruthy();
    expect(screen.getByText("2023-11-16 14:30")).toBeTruthy();
    expect(await screen.findByText("z")).toBeTruthy();
  });

  it("changing the engine redraws from the same answer and asks only for the new split", async () => {
    const { api, requests } = server();
    render(<Overview api={api} tz={TZ} />);
    await screen.findByText("10m 00s");
    fireEvent.change(screen.getByLabelText("Engine"), { target: { value: "wakatime" } });
    expect(await screen.findByLabelText("Tue 14 Nov: 1h 00m 00s, 11 heartbeats")).toBeTruthy();
    expect(await screen.findByText("50m 00s")).toBeTruthy(); // WakaTime's `a`: 3,000 s
    const days = requests.filter((r) => r.params["group_by"] === "day");
    expect(days).toHaveLength(1);
    expect(requests.at(-1)?.all.toString()).toBe(
      "subject=demo&tz=Asia%2FKolkata&engine=wakatime&group_by=project",
    );
  });

  it("keeps the split control on screen while a new split loads", async () => {
    let release = () => {};
    const gate = new Promise<void>((resolve) => (release = resolve));
    const { api } = server({ gates: { "durations language": gate } });
    render(<Overview api={api} tz={TZ} />);
    await screen.findByText("10m 00s");
    const select = screen.getByLabelText("Split by");
    fireEvent.change(select, { target: { value: "language" } });
    const split = await region("Breakdown");
    expect(split.getByText("Loading…")).toBeTruthy();
    expect(screen.getByLabelText("Split by")).toBe(select);
    release();
    expect(await split.findByText("python")).toBeTruthy();
    expect(split.getByText("11m 40s")).toBeTruthy();
  });

  it("drops a slow answer for the subject that was picked before", async () => {
    let release = () => {};
    const gate = new Promise<void>((resolve) => (release = resolve));
    const { api } = server({ gates: { "summary demo": gate } });
    render(<Overview api={api} tz={TZ} />);
    await screen.findByText("Credited time per day", { selector: "h2" });
    fireEvent.change(screen.getByLabelText("Subject"), { target: { value: "other" } });
    expect(await screen.findByText("2023-11-16 14:30")).toBeTruthy();
    release();
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.getByText("2023-11-16 14:30")).toBeTruthy();
    expect(screen.queryByText("2023-11-14 18:17")).toBeNull();
  });
});

describe("sections for the chosen subject", () => {
  const section = ({ subject, engine, onEngine }: Focus) => (
    <div>
      <p>
        section: {subject.subject} from {subject.first} to {subject.last} on {engine}
      </p>
      <button type="button" onClick={() => onEngine("wakatime")}>
        use wakatime
      </button>
    </div>
  );

  it("are given the subject and the engine, and follow a change of either", async () => {
    const { api } = server();
    render(<Overview api={api} tz={TZ} sections={section} />);
    expect(await screen.findByText("section: demo from 1699952400 to 1699966050 on hackatime")).toBeTruthy();
    // The engines the select offers come with the days, which are not there yet.
    await screen.findByText("10m 00s");

    fireEvent.change(screen.getByLabelText("Engine"), { target: { value: "wakatime" } });
    expect(await screen.findByText("section: demo from 1699952400 to 1699966050 on wakatime")).toBeTruthy();

    fireEvent.change(screen.getByLabelText("Subject"), { target: { value: "other" } });
    expect(await screen.findByText("section: other from 1699952400 to 1700125200 on wakatime")).toBeTruthy();
  });

  it("can change the engine the page shows", async () => {
    const { api } = server();
    render(<Overview api={api} tz={TZ} sections={section} />);
    fireEvent.click(await screen.findByRole("button", { name: "use wakatime" }));
    expect(await screen.findByLabelText("Tue 14 Nov: 1h 00m 00s, 11 heartbeats")).toBeTruthy();
    expect((screen.getByLabelText("Engine") as HTMLSelectElement).value).toBe("wakatime");
  });

  it("sit between the days and the split", async () => {
    const { api } = server();
    render(<Overview api={api} tz={TZ} sections={section} />);
    const mine = await screen.findByText(/^section: demo/);
    const days = await screen.findByRole("region", { name: "Credited time per day" });
    const split = await screen.findByRole("region", { name: "Breakdown" });
    expect(days.compareDocumentPosition(mine) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(mine.compareDocumentPosition(split) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("are not shown when there are none", async () => {
    const { api } = server();
    render(<Overview api={api} tz={TZ} />);
    await screen.findByText("10m 00s");
    expect(screen.queryByText(/^section:/)).toBeNull();
  });
});

describe("what goes wrong", () => {
  it("says how to import when nothing is stored", async () => {
    const { api } = server({ subjects: [] });
    render(<Overview api={api} tz={TZ} />);
    expect(await screen.findByText(/No heartbeats are stored yet/)).toBeTruthy();
    expect(screen.getByText("heartline import FILE --subject NAME")).toBeTruthy();
  });

  it("shows the API's reason when a request is refused", async () => {
    const { api } = server({ summaryStatus: 404 });
    render(<Overview api={api} tz={TZ} />);
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toBe("no heartbeats for subject 'demo'");
    const engines = await region("Credited time by engine"); // the rest still shows
    expect(engines.getByText("12m 30s")).toBeTruthy();
  });
});
