import type { RefCallback } from "react";

/** The `ref` of a box that scrolls sideways when a table in it is wider than the page.
 *
 * A box that scrolls must be reachable by the keyboard (WCAG 2.1.1, axe's `scrollable-region-focusable`):
 * a person without a mouse can only scroll what they can focus. So while the box overflows it is a tab
 * stop with a role and a name, and when it does not it is none of those, since a stop in front of every
 * table of a wide page would only be noise. The attributes are set on the element and not by React, so
 * a render does not undo them. A page without `ResizeObserver` (the unit tests' DOM) keeps the box as it was. */
export function scrollable(label: string): RefCallback<HTMLElement> {
  const known = refs.get(label);
  if (known !== undefined) return known;
  const made: RefCallback<HTMLElement> = (box) => {
    if (box === null || typeof ResizeObserver === "undefined") return;
    const set = () => mark(box, label);
    const observer = new ResizeObserver(set);
    observer.observe(box);
    if (box.firstElementChild !== null) observer.observe(box.firstElementChild);
    set();
    return () => observer.disconnect();
  };
  refs.set(label, made);
  return made;
}

/** One callback for each label, so that a render hands React the same `ref` and it is not called again. */
const refs = new Map<string, RefCallback<HTMLElement>>();

/** Whether `box` has something to scroll to, and the attributes that go with it. */
export function mark(box: HTMLElement, label: string): void {
  if (box.scrollWidth > box.clientWidth) {
    box.setAttribute("tabindex", "0");
    box.setAttribute("role", "region");
    box.setAttribute("aria-label", label);
  } else {
    box.removeAttribute("tabindex");
    box.removeAttribute("role");
    box.removeAttribute("aria-label");
  }
}
