"""`python -m vaani.usage`: today's provider requests against their daily caps.

Run from backend/ (the server may be running). Prints one plain ASCII table:
one row per capped provider+model in config.toml's [budget.caps], plus one
per provider+model that sent requests today. Each count is "today" in its
own reset zone ([budget].reset_zones), as the server counts it.

The database is opened READ-ONLY (SQLite's mode=ro): this never migrates
the file, never writes, and never imports vaani.app (which would). A file
still below schema v11 has no provider_usage table yet: that is said and
the table is not printed. No key is read or printed.
"""

import sqlite3
import sys
from datetime import UTC

from vaani.config import BudgetSettings, Settings
from vaani.db import resolve
from vaani.providers.budget import Budget


def main() -> int:
    settings = Settings()
    path = resolve(settings.db.path)
    if not path.exists():
        print(f"no database at {path}")
        return 1
    conn = sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        version = conn.execute("PRAGMA user_version").fetchone()[0]
        if version < 11:
            print(f"database is at schema v{version}; start the server once to add")
            print("provider_usage (schema v11)")
            return 1
        rows = [dict(r) for r in conn.execute("SELECT * FROM provider_usage")]
    finally:
        conn.close()
    print(table(Budget(settings.budget, rows=rows), settings.budget))
    return 0


def table(budget: Budget, cfg: BudgetSettings) -> str:
    """The ASCII table (tests call this with a fake clock). A cap set for a
    whole provider ("openrouter") is one row, "(all models)"."""
    keys = {(p, m) for p, m in budget.today() if p not in cfg.caps}
    for key in cfg.caps:
        provider, _, model = key.partition(":")
        keys.add((provider, model or "(all models)"))
    rows = [("provider", "model", "today", "cap", "used", "skips at", "resets (UTC)")]
    for provider, model in sorted(keys):
        cap = budget.cap(provider, model)
        used = budget.used(provider, model)
        reset = budget.resets_at(budget.zone(provider)).astimezone(UTC)
        rows.append(
            (
                provider,
                model,
                str(used),
                str(cap) if cap is not None else "-",
                f"{100 * used / cap:.0f}%" if cap else "-",
                str(int(cfg.skip_at * cap)) if cap else "-",
                f"{reset:%Y-%m-%d %H:%M}",
            )
        )
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    lines = [
        "  ".join(c.ljust(w) for c, w in zip(row, widths, strict=True)) for row in rows
    ]
    lines.insert(1, "  ".join("-" * w for w in widths))
    return "\n".join(line.rstrip() for line in lines)


if __name__ == "__main__":
    sys.exit(main())
