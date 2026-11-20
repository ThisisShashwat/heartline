"""The cohort tables an app has built, kept for the next request that asks for the same one."""

import threading
from collections import OrderedDict
from collections.abc import Callable, Hashable

from heartline.cohort.table import CohortTable


class TableCache:
    """The last few cohort tables, by what they were looked at with.

    The app opens its database read-only and keeps it open until it stops, so no one can change
    what a table was built from, and the dashboard asks for one table three times (to show it, to
    sort it and to look for its outliers) at about half a second a subject each. One lock covers
    a build, so requests that arrive together share it instead of each building their own. The
    oldest table goes when more than `size` are held.
    """

    def __init__(self, size: int = 4) -> None:
        self.size = size
        self._tables: OrderedDict[Hashable, CohortTable] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: Hashable, build: Callable[[], CohortTable]) -> CohortTable:
        """The table held for `key`, else `build()`'s, which is kept unless it raises."""
        with self._lock:
            if key in self._tables:
                self._tables.move_to_end(key)
                return self._tables[key]
            table = build()
            self._tables[key] = table
            if len(self._tables) > self.size:
                self._tables.popitem(last=False)
            return table
