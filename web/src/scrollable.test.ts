import { afterEach, describe, expect, it, vi } from "vitest";
import { mark, scrollable } from "./scrollable";

/** A box whose widths are set by the test, since a DOM without layout has none. */
function box(scrollWidth: number, clientWidth: number) {
  const el = document.createElement("div");
  el.appendChild(document.createElement("table"));
  Object.defineProperty(el, "scrollWidth", { configurable: true, value: scrollWidth });
  Object.defineProperty(el, "clientWidth", { configurable: true, value: clientWidth });
  return el;
}

const attributes = (el: HTMLElement) => [el.getAttribute("tabindex"), el.getAttribute("role"), el.getAttribute("aria-label")];

afterEach(() => vi.unstubAllGlobals());

describe("mark", () => {
  it("makes a box that has something to scroll to a named stop of the keyboard", () => {
    const el = box(800, 390);
    mark(el, "The cohort");
    expect(attributes(el)).toEqual(["0", "region", "The cohort"]);
  });

  it("leaves a box that fits as it was: no stop, no role, no name", () => {
    const el = box(390, 390);
    mark(el, "The cohort");
    expect(attributes(el)).toEqual([null, null, null]);
  });

  it("takes the attributes back when the box stops overflowing", () => {
    const el = box(800, 390);
    mark(el, "The cohort");
    Object.defineProperty(el, "scrollWidth", { configurable: true, value: 390 });
    mark(el, "The cohort");
    expect(attributes(el)).toEqual([null, null, null]);
  });
});

describe("scrollable", () => {
  it("does nothing where there is no ResizeObserver, and for no element", () => {
    vi.stubGlobal("ResizeObserver", undefined);
    const el = box(800, 390);
    expect(scrollable("A")(el)).toBeUndefined();
    expect(attributes(el)).toEqual([null, null, null]);
    expect(scrollable("A")(null)).toBeUndefined();
  });

  it("marks the box when it is attached and again when its size changes, and stops watching", () => {
    let notify: () => void = () => {};
    const observed: Element[] = [];
    const disconnect = vi.fn();
    vi.stubGlobal(
      "ResizeObserver",
      class {
        constructor(callback: () => void) {
          notify = callback;
        }
        observe(element: Element) {
          observed.push(element);
        }
        disconnect = disconnect;
      },
    );
    const el = box(800, 390);
    const cleanup = scrollable("The days")(el);
    expect(attributes(el)).toEqual(["0", "region", "The days"]);
    expect(observed).toEqual([el, el.firstElementChild]);

    Object.defineProperty(el, "clientWidth", { configurable: true, value: 1280 });
    notify();
    expect(attributes(el)).toEqual([null, null, null]);

    expect(typeof cleanup).toBe("function");
    (cleanup as () => void)();
    expect(disconnect).toHaveBeenCalledOnce();
  });

  it("hands React the same callback for the same label, so a render does not attach again", () => {
    expect(scrollable("same")).toBe(scrollable("same"));
    expect(scrollable("same")).not.toBe(scrollable("other"));
  });
});
