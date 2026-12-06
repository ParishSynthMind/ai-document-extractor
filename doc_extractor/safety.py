"""Two safety checks shared by the QuickBooks and Xero add-ons.

1. check_totals: before anything is posted, the line items plus tax must add up
   to the invoice's printed total. If they don't, the invoice is held for a person.
2. PostedLedger: a local, append-only record of every invoice this tool has
   posted. An invoice already in it is refused, in the same run and in later
   runs, even if the accounting system's own lookup would have missed it.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path

TOLERANCE = 0.01  # one cent of rounding on the headline figures


def _num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def check_totals(line_items, subtotal, tax, total) -> list[str]:
    """Reasons to hold an invoice because its figures don't add up. Empty list means they do.

    Each line's amount is already rounded to the cent, so a sum of many lines can
    drift from a printed figure by a fraction of a cent per line; the allowance
    for the line sum grows by half a cent per extra line, and no more.
    """
    holds: list[str] = []
    amounts = [li.amount for li in line_items if _num(li.amount)]
    if line_items and len(amounts) != len(line_items):
        holds.append("line items: at least one line has no readable amount")
    if not _num(total):
        return holds  # a missing total is held by the field check
    line_sum = round(sum(amounts), 2)
    tax_v = tax if _num(tax) else 0.0
    allowance = TOLERANCE + 0.005 * max(0, len(amounts) - 1)

    expected_net = subtotal if _num(subtotal) else total - tax_v
    if amounts and abs(line_sum - expected_net) > allowance:
        holds.append(f"line items add up to {line_sum:.2f} but the invoice's net amount is {expected_net:.2f}")
    if _num(subtotal) and abs(subtotal + tax_v - total) > TOLERANCE:
        holds.append(f"subtotal {subtotal:.2f} + tax {tax_v:.2f} does not equal total {total:.2f}")
    return holds


def _norm(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip().casefold()


def invoice_key(scope: str, supplier, number, date, total) -> str:
    """A stable key for one invoice in one accounting company: same supplier, number, date and
    total (to the cent) give the same key, whatever the spacing or letter case."""
    cents = "" if not _num(total) else str(round(float(total) * 100))
    raw = "|".join([_norm(scope), _norm(supplier), _norm(number), _norm(date), cents])
    return hashlib.sha256(raw.encode()).hexdigest()


class PostedLedger:
    """One JSON line per posted invoice, appended and flushed to disk before the push is reported.

    `scope` names the accounting company ("quickbooks:<realm id>", "xero:<tenant id>"), so the
    same invoice can still go to a second, different company. Two runs at once are safe: reads
    and writes hold a file lock.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)

    def _read(self) -> dict[str, dict]:
        found: dict[str, dict] = {}
        if not self.path.exists():
            return found
        for n, line in enumerate(self.path.read_text(encoding="utf-8").splitlines(), start=1):
            if not line.strip():
                continue
            try:
                rec = json.loads(line)
            except json.JSONDecodeError as exc:
                # refusing is safer than guessing: a damaged ledger could hide a posted invoice
                raise RuntimeError(f"{self.path} line {n} is not valid JSON; fix or remove it before posting") from exc
            found[rec["key"]] = rec
        return found

    def find(self, scope, supplier, number, date, total) -> dict | None:
        return self._read().get(invoice_key(scope, supplier, number, date, total))

    def record(self, scope, supplier, number, date, total, system: str, record_id: str) -> dict:
        key = invoice_key(scope, supplier, number, date, total)
        rec = {"key": key, "posted_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
               "system": system, "scope": scope, "supplier": supplier, "invoice_number": number,
               "invoice_date": date, "total": total, "record_id": record_id}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "a", encoding="utf-8") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            fh.write(json.dumps(rec) + "\n")
            fh.flush()
            os.fsync(fh.fileno())
        return rec
