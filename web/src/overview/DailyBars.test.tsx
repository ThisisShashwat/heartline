/* The daily bars are one stop of the keyboard (T093a): a roving tabindex over four days, the first
   of them on 2023-11-14, the third a quiet one. */
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { engine, group } from "../testing";
import { DailyBars } from "./DailyBars";

afterEach(cleanup);

const DAYS = engine("hackatime", [
  group({ day: "2023-11-14" }, 300, 4),
  group({ day: "2023-11-15" }, 900, 6),
  group({ day: "2023-11-17" }, 600, 5),
]);

const days = () => screen.getAllByRole("listitem");
const tabindexes = () => days().map((day) => day.getAttribute("tabindex"));
const arrow = (key: string) => fireEvent.keyDown(screen.getByRole("list", { name: "Credited time per day" }), { key });

describe("the daily bars and the keyboard", () => {
  it("are one stop: the first day takes the Tab and every other is skipped", () => {
    render(<DailyBars engine={DAYS} tz="UTC" />);
    expect(days()).toHaveLength(4); // the 16th has no credit and is a column all the same
    expect(tabindexes()).toEqual(["0", "-1", "-1", "-1"]);
  });

  it("move the stop and the focus with the arrows, and stop at the ends", () => {
    render(<DailyBars engine={DAYS} tz="UTC" />);
    arrow("ArrowRight");
    expect(tabindexes()).toEqual(["-1", "0", "-1", "-1"]);
    expect(document.activeElement).toBe(days()[1]);
    arrow("ArrowRight");
    arrow("ArrowRight");
    arrow("ArrowRight");
    expect(tabindexes()).toEqual(["-1", "-1", "-1", "0"]);
    expect(document.activeElement).toBe(days()[3]);
    arrow("ArrowLeft");
    expect(document.activeElement).toBe(days()[2]);
    arrow("Home");
    expect(document.activeElement).toBe(days()[0]);
    arrow("ArrowLeft");
    expect(tabindexes()).toEqual(["0", "-1", "-1", "-1"]);
    arrow("End");
    expect(document.activeElement).toBe(days()[3]);
  });

  it("keep the stop on the day the mouse or the screen reader chose", () => {
    render(<DailyBars engine={DAYS} tz="UTC" />);
    fireEvent.focus(days()[2] as HTMLElement);
    expect(tabindexes()).toEqual(["-1", "-1", "0", "-1"]);
  });

  it("leave every other key to the page", () => {
    render(<DailyBars engine={DAYS} tz="UTC" />);
    const press = fireEvent.keyDown(screen.getByRole("list", { name: "Credited time per day" }), { key: "Tab" });
    expect(press).toBe(true); // not cancelled
    expect(tabindexes()).toEqual(["0", "-1", "-1", "-1"]);
  });

  it("say how to move, and the list is described by it", () => {
    render(<DailyBars engine={DAYS} tz="UTC" />);
    const hint = screen.getByText(/Left and right arrows, Home and End move between the days\./);
    expect(screen.getByRole("list", { name: "Credited time per day" }).getAttribute("aria-describedby")).toBe(hint.id);
  });

  it("have a stop that exists when another engine has fewer days", () => {
    const { rerender } = render(<DailyBars engine={DAYS} tz="UTC" />);
    arrow("End");
    rerender(<DailyBars engine={engine("wakatime", [group({ day: "2023-11-14" }, 300, 4)])} tz="UTC" />);
    expect(tabindexes()).toEqual(["0"]);
  });
});
