"""What the user asked a public demo to keep out (T118a), spelled out for the tests that search a
built folder. It is a second copy of the list on purpose: `heartline.demo.markers.MARKERS` is what
the build scans for, and a test that took its patterns from there could not notice a marker that
had been taken out of it. Case does not matter."""

NAMED = [
    r"the author",
    r"me",
    r"C:[\\/]+Users",
    r"Hack\s*Club\s*The team",
    r"runs\.jsonl",
    r"scheduler",
    r"\b1x8\b",
]
BINARY = {".png", ".jpg", ".jpeg", ".gif", ".ico", ".woff", ".woff2", ".ttf", ".eot", ".zip"}
