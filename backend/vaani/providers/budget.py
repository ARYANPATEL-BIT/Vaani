"""Daily request budgets: count each provider+model's requests per day, and
tell a chain to skip an entry that is near its free-tier cap.

Free tiers limit requests PER DAY (Groq: 1000 a day for gpt-oss-20b). Past
the limit every request gets a 429, so a chain that keeps trying the first
entry wastes a round trip on every call. Counting our own requests lets the
chain skip that entry BEFORE sending anything.

THE RULES (caps and zones are in config.toml's [budget]):
  * a request is counted when it is sent, success or not, like spend.py;
  * an entry is skipped once today's count reaches skip_at (90%) of its
    cap, until the count resets: the 10% left is headroom for requests we
    did not count (another process, a script);
  * "today" is the date in the provider's reset zone: midnight Pacific for
    Gemini, midnight UTC for the rest;
  * a 429 with Retry-After skips that entry until then. That one lives in
    memory only: it is seconds or minutes, not worth a database row.

PERSISTED. Every count is also written to the provider_usage table through
the process's one DbWriter (db.py), fire-and-forget: put on its queue, never
awaited, so the talk path never waits for the disk. At startup today's rows
are read back (`load_rows`), so a restart does not forget the day's count.

Only one process should run against a database: two servers would each
count only their own requests.
"""

import logging
import sqlite3
from collections import defaultdict
from collections.abc import Callable, Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from vaani.config import BudgetSettings
from vaani.db import DbWriter

log = logging.getLogger("vaani.providers.budget")

# One row per (day, provider, model); +n on every request (n = 1, or 2).
UPSERT = (
    "INSERT INTO provider_usage (day, provider, model, requests) "
    "VALUES (:day, :provider, :model, :n) "
    "ON CONFLICT (day, provider, model) DO UPDATE SET requests = requests + :n"
)


def utc_now() -> datetime:
    return datetime.now(UTC)


class Budget:
    """The process's request counts. ONE per process, shared by every chain,
    so talk, the judge and analysis all count against the same cap."""

    def __init__(
        self,
        cfg: BudgetSettings,
        db: DbWriter | None = None,  # None: counts in memory only
        rows: Iterable[dict] = (),  # provider_usage rows from load_rows
        now: Callable[[], datetime] = utc_now,  # a fake clock in tests
    ) -> None:
        self._cfg = cfg
        self._db = db
        self._now = now
        # (day, provider, model) -> requests that day.
        self._counts: dict[tuple[str, str, str], int] = defaultdict(int)
        for row in rows:
            self._counts[(row["day"], row["provider"], row["model"])] = row["requests"]
        # (provider, model) -> skipped until this time (Retry-After).
        self._blocked_until: dict[tuple[str, str], datetime] = {}

    # --- what the chain calls ------------------------------------------------

    def skip_reason(self, provider: str, model: str) -> tuple[str, str] | None:
        """(kind, why) when this entry must be skipped now, else None.

        kind "Skipped": its daily budget is used up to skip_at, so only the
        next reset helps. kind "RetryAfter": a 429 asked us to wait, which is
        seconds or minutes. Background jobs treat the two differently
        (lectures/model.ExhaustedRetry)."""
        until = self._blocked_until.get((provider, model))
        if until is not None and self._now() < until:
            return ("RetryAfter", f"Retry-After until {until:%H:%M:%S} UTC")
        cap = self.cap(provider, model)
        used = self.used(provider, model)
        if cap is not None and used >= self._cfg.skip_at * cap:
            return ("Skipped", f"{used} of {cap} requests used today")
        return None

    def count(self, provider: str, model: str, n: int = 1) -> None:
        """`n` requests are being sent: +n in memory, +n in the database.
        n is 2 for live Groq Whisper's language pick (asr/groq.py)."""
        day = self.day(provider)
        self._counts[(day, provider, model)] += n
        if self._db is not None:
            # Fire-and-forget: the writer thread runs it; nobody waits.
            row = {"day": day, "provider": provider, "model": model, "n": n}
            self._db.submit("provider_usage", [(UPSERT, row)])

    def back_off(self, provider: str, model: str, seconds: float) -> None:
        """A 429 asked for `seconds`: skip this entry until they are up."""
        self._blocked_until[(provider, model)] = self._now() + timedelta(
            seconds=seconds
        )
        log.info("%s:%s skipped for %.0f s (Retry-After)", provider, model, seconds)

    def seconds_to_reset(self) -> float:
        """Seconds until the next midnight in ANY reset zone: the soonest
        moment some entry's count starts again from 0."""
        now = self._now()
        return min((self.resets_at(z) - now).total_seconds() for z in self._zones())

    # --- what usage.py also reads ---------------------------------------------

    def cap(self, provider: str, model: str) -> int | None:
        """The entry's cap: "provider:model" first, then "provider"."""
        caps = self._cfg.caps
        return caps.get(f"{provider}:{model}", caps.get(provider))

    def used(self, provider: str, model: str) -> int:
        """Today's requests that count against this entry's cap. A cap set
        for the whole provider ("openrouter") counts all its models."""
        day = self.day(provider)
        if f"{provider}:{model}" in self._cfg.caps or provider not in self._cfg.caps:
            return self._counts.get((day, provider, model), 0)
        return sum(
            n for (d, p, _), n in self._counts.items() if d == day and p == provider
        )

    def today(self) -> dict[tuple[str, str], int]:
        """(provider, model) -> today's requests, each in its own zone."""
        return {
            (p, m): n for (d, p, m), n in self._counts.items() if d == self.day(p) and n
        }

    def zone(self, provider: str) -> ZoneInfo:
        return ZoneInfo(self._cfg.reset_zones.get(provider, "UTC"))

    def day(self, provider: str) -> str:
        """Today's date in the provider's reset zone, e.g. "2026-12-10"."""
        return self._now().astimezone(self.zone(provider)).date().isoformat()

    def resets_at(self, zone: ZoneInfo) -> datetime:
        """The next midnight in `zone`, as an aware datetime."""
        local = self._now().astimezone(zone)
        midnight = datetime.combine(
            local.date() + timedelta(days=1), datetime.min.time()
        )
        return midnight.replace(tzinfo=zone)

    def _zones(self) -> list[ZoneInfo]:
        return [ZoneInfo("UTC")] + [ZoneInfo(z) for z in self._cfg.reset_zones.values()]


def load_rows(path: Path, days: set[str]) -> list[dict]:
    """provider_usage rows for `days` (today's date in every reset zone),
    read with a short-lived connection at startup, after open_db has
    brought the file to schema v11."""
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        marks = ", ".join("?" for _ in days)
        rows = conn.execute(
            f"SELECT day, provider, model, requests FROM provider_usage "
            f"WHERE day IN ({marks})",
            sorted(days),
        ).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows]


def open_budget(cfg: BudgetSettings, db: DbWriter | None, path: Path) -> Budget:
    """The process's Budget, with today's persisted counts loaded."""
    if db is None:
        return Budget(cfg)
    now = utc_now()
    zones = ["UTC", *cfg.reset_zones.values()]
    days = {now.astimezone(ZoneInfo(z)).date().isoformat() for z in zones}
    budget = Budget(cfg, db, load_rows(path, days))
    log.info("daily budgets: %d counts loaded for today", len(budget.today()))
    return budget
