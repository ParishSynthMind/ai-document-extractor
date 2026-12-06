"""Build a batch of invented USD supplier invoices for the time-saved run.

Every company, number and amount is made up (seeded, so the batch is the same every time).
Usage:  python scripts/make_timing_batch.py OUT_DIR [COUNT]
"""
from __future__ import annotations

import random
import sys
from datetime import date, timedelta
from pathlib import Path

SUPPLIERS = ["Northgate Facilities", "Alder & Pine Catering", "Brightline Couriers", "Copperfield Print Co",
             "Harbour Street Cleaning", "Lumen Electrical Services", "Maple Row Stationers", "Orchard IT Support",
             "Quarry Lane Signage", "Redwood Security Systems", "Silverbrook Telecom", "Tidewater Water Coolers",
             "Union Square Training", "Vantage Point Marketing", "Willow Creek Plumbing"]
LINES = [("Managed IT support, monthly", 1, 950.0), ("Microsoft 365 Business licences", 12, 22.0),
         ("Office cleaning, weekly visit", 4, 85.0), ("Business cards, box of 500", 3, 38.5),
         ("Toner cartridge", 5, 61.0), ("Printing, flyers A5 run of 1000", 1, 140.0),
         ("Consulting, hourly", 6, 95.0), ("Signage, vinyl banner", 2, 120.0),
         ("Laptop repair, screen replacement", 1, 185.0), ("Paper towels and soap, case", 6, 24.0)]
MONTHS = ["October", "November"]


def make(out: Path, count: int) -> None:
    from reportlab.lib.pagesizes import LETTER
    from reportlab.pdfgen import canvas

    rng = random.Random(2026)
    out.mkdir(parents=True, exist_ok=True)
    for i in range(count):
        name = f"{SUPPLIERS[i % len(SUPPLIERS)]}{' LLC' if i < len(SUPPLIERS) else ' Inc.'}"
        number = f"T{10400 + i * 7}"
        day = rng.randint(1, 27)
        month = MONTHS[i % 2]
        due = (date(2026, 10 if month == "October" else 11, day) + timedelta(days=30)).strftime("%B %-d, %Y")
        rows = rng.sample(LINES, rng.randint(2, 4))
        c = canvas.Canvas(str(out / f"timing_invoice_{i + 1:02d}.pdf"), pagesize=LETTER)
        w, h = LETTER
        c.setFont("Helvetica-Bold", 18)
        c.drawString(50, h - 70, name)
        c.setFont("Helvetica", 9)
        c.drawString(50, h - 86, f"{100 + i} Example Road, Springfield, ZZ 00000")
        c.setFont("Helvetica-Bold", 16)
        c.drawRightString(w - 50, h - 70, "INVOICE")
        c.setFont("Helvetica", 10)
        y = h - 130
        for label, value in [("Invoice No:", number), ("Invoice Date:", f"{month} {day}, 2026"),
                             ("Due Date:", due), ("Terms:", "Net 30")]:
            c.drawString(360, y, label)
            c.drawString(450, y, value)
            y -= 16
        c.drawString(50, h - 130, "Bill to:")
        c.drawString(50, h - 146, "Example Clinic Group Inc.")
        y = h - 240
        c.setFont("Helvetica-Bold", 10)
        for x, t in [(50, "Description"), (330, "Qty"), (390, "Rate"), (480, "Amount")]:
            c.drawString(x, y, t)
        c.line(50, y - 4, w - 50, y - 4)
        c.setFont("Helvetica", 10)
        y -= 20
        subtotal = 0.0
        for desc, qty, price in rows:
            c.drawString(50, y, desc)
            c.drawString(330, y, str(qty))
            c.drawString(390, y, f"${price:,.2f}")
            c.drawString(480, y, f"${qty * price:,.2f}")
            subtotal += qty * price
            y -= 16
        tax = round(subtotal * 0.05, 2)
        y -= 10
        for label, value in [("Subtotal", subtotal), ("Sales tax", tax), ("Total due (USD)", subtotal + tax)]:
            c.drawString(390, y, label)
            c.drawString(480, y, f"${value:,.2f}")
            y -= 16
        c.save()


if __name__ == "__main__":
    make(Path(sys.argv[1]), int(sys.argv[2]) if len(sys.argv) > 2 else 25)
