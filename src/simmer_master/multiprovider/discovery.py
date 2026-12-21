"""Read-only, scope-bound primitives for a dynamic provider catalog."""

from dataclasses import dataclass
from math import isfinite
from time import monotonic
from typing import Callable, Generic, TypeVar

T = TypeVar("T")


@dataclass(frozen=True)
class CatalogPage(Generic[T]):
    rows: tuple[T, ...]
    next_page: str | None


@dataclass(frozen=True)
class CatalogScan(Generic[T]):
    rows: tuple[T, ...]
    complete: bool
    reason: str | None
    age_seconds: float


def scan_catalog(
    read_page: Callable[[str | None], CatalogPage[T]],
    identify: Callable[[T], str],
    *,
    max_pages: int,
    max_age_seconds: float,
    clock: Callable[[], float] = monotonic,
) -> CatalogScan[T]:
    """Collect pages from a trusted host-bound reader, not caller-supplied URLs.

    Never expose upstream cursors or raw errors. 'complete' means the adapter
    reached its terminal page within this scan, not an atomic provider snapshot.
    Duplicated identities across pages are treated as pagination drift; no
    values are inferred from absent data. Results older than the scan budget
    are withheld rather than presented as current or as an empty catalog.
    """
    if (type(max_pages) is not int or not 1 <= max_pages <= 100
            or type(max_age_seconds) not in (int, float)
            or not isfinite(max_age_seconds) or not 0 < max_age_seconds <= 600):
        raise ValueError("Invalid catalog scan bounds")
    def read_time():
        try:
            now = clock()
            return now if type(now) in (float, int) and isfinite(now) else None
        except Exception:
            return None

    start = read_time()
    if start is None:
        return CatalogScan((), False, "CLOCK_UNCERTAIN", 0.0)
    latest = start
    rows = []
    cursor = None
    cursors = set()
    identities = set()

    def elapsed():
        nonlocal latest
        now = read_time()
        if now is None or now < latest:
            return None
        latest = now
        age = now - start
        return age if isfinite(age) else None

    def stop(age, reason=None):
        if age is None:
            return CatalogScan((), False, "CLOCK_UNCERTAIN", 0.0)
        if age >= max_age_seconds:
            return CatalogScan((), False, "STALE_SCAN", age)
        return CatalogScan(tuple(rows), reason is None, reason, age)

    for _ in range(max_pages):
        age = elapsed()
        if age is None or age >= max_age_seconds:
            return stop(age)
        try:
            page = read_page(cursor)
        except Exception:
            return stop(elapsed(), "UPSTREAM_READ_FAILED")
        age = elapsed()
        if age is None or age >= max_age_seconds:
            return stop(age)
        if (type(page) is not CatalogPage or type(page.rows) is not tuple
                or len(page.rows) > 1000 or (page.next_page is not None
                and (type(page.next_page) is not str or not page.next_page
                     or len(page.next_page) > 4096))):
            return stop(age, "INVALID_PAGE")
        staged = set()
        for row in page.rows:
            try:
                key = identify(row)
            except Exception:
                return stop(age, "INVALID_PAGE")
            if type(key) is not str or not key or len(key) > 512:
                return stop(age, "INVALID_PAGE")
            if key in identities or key in staged:
                return stop(age, "PAGINATION_DRIFT")
            staged.add(key)
        new_cursor = page.next_page
        if new_cursor is not None and new_cursor in cursors:
            return stop(age, "CURSOR_REPEATED")
        rows.extend(page.rows)
        identities.update(staged)
        if new_cursor is None:
            return stop(elapsed())
        cursors.add(new_cursor)
        cursor = new_cursor
    return stop(elapsed(), "PAGE_BUDGET")
