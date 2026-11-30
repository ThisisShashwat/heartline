import { join, resolve } from "node:path";
import { pathToFileURL } from "node:url";

/** The built static demo (`uv run heartline demo build`), which these tests open from disk with no
 * server behind it. tests/demo/test_site.py builds one and says where in HEARTLINE_DEMO_DIR; by hand
 * it is `build/demo` in the repository. Playwright runs from `web/`. */
export const SITE = resolve(process.env.HEARTLINE_DEMO_DIR ?? join(process.cwd(), "..", "build", "demo"));

/** The `file://` URL of a file of the site, given its path inside the site folder. */
export const at = (path: string) => pathToFileURL(join(SITE, path)).href;
