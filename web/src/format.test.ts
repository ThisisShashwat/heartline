import { describe, expect, it } from "vitest";
import { formatCount, formatDay, formatDuration, formatHours, formatInstant } from "./format";

describe("formatDuration", () => {
  it.each([
    [0, "0s"],
    [45, "45s"],
    [59.4, "59s"],
    [59.5, "1m 00s"],
    [60, "1m 00s"],
    [750, "12m 30s"],
    [3599, "59m 59s"],
    [3600, "1h 00m 00s"],
    [13650, "3h 47m 30s"],
    [360000, "100h 00m 00s"],
  ])("%s seconds is %s", (seconds, text) => {
    expect(formatDuration(seconds)).toBe(text);
  });

  it.each([-1, Number.NaN, Number.POSITIVE_INFINITY])("%s is a dash", (seconds) => {
    expect(formatDuration(seconds)).toBe("-");
  });
});

describe("formatHours", () => {
  it("is hours with two decimals", () => {
    expect(formatHours(13650)).toBe("3.79 h");
    expect(formatHours(0)).toBe("0.00 h");
    expect(formatHours(5400)).toBe("1.50 h");
  });
});

describe("formatCount", () => {
  it("groups thousands", () => {
    expect(formatCount(999)).toBe("999");
    expect(formatCount(1234567)).toBe("1,234,567");
  });
});

describe("formatDay", () => {
  it("names the weekday and the month", () => {
    expect(formatDay("2023-11-14")).toBe("Tue 14 Nov");
    expect(formatDay("2024-02-29")).toBe("Thu 29 Feb");
    expect(formatDay("2023-12-31")).toBe("Sun 31 Dec");
  });

  it("returns what is not a calendar day as it is", () => {
    expect(formatDay("not a day")).toBe("not a day");
    expect(formatDay("")).toBe("");
  });
});

describe("formatInstant", () => {
  // 1699952400 is 2023-11-14 09:00:00 UTC.
  it("reads the instant in the zone", () => {
    expect(formatInstant(1699952400, "UTC")).toBe("2023-11-14 09:00");
    expect(formatInstant(1699952400, "Asia/Kolkata")).toBe("2023-11-14 14:30");
    expect(formatInstant(1699952400, "America/New_York")).toBe("2023-11-14 04:00");
  });

  it("writes midnight as 00 and not 24, and crosses the date line of the zone", () => {
    // 2023-11-14 18:30:00 UTC is midnight on the 15th in Kolkata.
    expect(formatInstant(1699986600, "Asia/Kolkata")).toBe("2023-11-15 00:00");
  });
});
