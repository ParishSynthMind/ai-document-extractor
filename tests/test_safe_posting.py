"""Safe posting: the totals check and the never-post-twice record, for QuickBooks and Xero.
Both accounting systems are fakes over HTTP (see test_quickbooks.py and test_xero.py)."""
import json
import threading

import pytest
import responses
from conftest import answer
from test_quickbooks import RULES as QBO_RULES
from test_quickbooks import FakeQBO, MemoryStore, QBOClient
from test_quickbooks import make_result as qbo_result
from test_quickbooks import summit_lines as qbo_lines
from test_xero import RULES as XERO_RULES
from test_xero import FakeXero, XeroClient
from test_xero import make_result as xero_result
from test_xero import store as xero_store
from test_xero import summit_lines as xero_lines

from doc_extractor.quickbooks import cli as qbo_cli
from doc_extractor.quickbooks.bills import BillPusher, plan_bill
from doc_extractor.quickbooks.client import QBOValidationError
from doc_extractor.quickbooks.line_items import LineItem
from doc_extractor.safety import PostedLedger, check_totals, invoice_key
from doc_extractor.xero import cli as xero_cli
from doc_extractor.xero.bills import XeroBillPusher, plan_xero_bill
from doc_extractor.xero.client import XeroValidationError


@pytest.fixture
def qbo():
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        yield FakeQBO(rsps)


@pytest.fixture
def xero():
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        yield FakeXero(rsps)


def L(*amounts):
    return [LineItem(f"line {i}", a, 1, a, "high") for i, a in enumerate(amounts, start=1)]


# ---- the totals check on its own ------------------------------------------------

def test_totals_match_is_not_held():
    assert check_totals(L(100.0, 50.0), 150.0, 7.5, 157.5) == []


def test_totals_match_without_a_subtotal_or_tax():
    assert check_totals(L(100.0, 50.0), None, None, 150.0) == []
    assert check_totals(L(100.0, 50.0), None, 7.5, 157.5) == []


def test_totals_mismatch_is_held_with_the_reason():
    reasons = check_totals(L(100.0, 50.0), 150.0, 7.5, 160.0)
    assert any("subtotal 150.00 + tax 7.50 does not equal total 160.00" in r for r in reasons)
    reasons = check_totals(L(100.0, 40.0), 150.0, 7.5, 157.5)
    assert any("line items add up to 140.00 but the invoice's net amount is 150.00" in r for r in reasons)


def test_no_subtotal_printed_the_lines_must_still_reach_total_minus_tax():
    assert check_totals(L(100.0, 40.0), None, 7.5, 157.5)


def test_one_cent_of_rounding_is_allowed_two_are_not():
    assert check_totals(L(100.0, 50.0), 150.0, 7.5, 157.51) == []  # subtotal + tax is 1 cent out
    assert check_totals(L(100.0, 50.0), 150.0, 7.5, 157.52) != []


def test_many_lines_get_a_little_more_rounding_room():
    # 30 lines of 3.333 each rounded to 3.33 sum to 99.90, the printed subtotal is 100.00
    lines = L(*([3.33] * 30))
    assert check_totals(lines, 99.95, 0, 99.95) == []  # 5 cents of drift over 30 lines is rounding
    assert check_totals(lines, 100.50, 0, 100.50) != []  # 60 cents is not


def test_missing_or_unreadable_lines_are_held():
    assert check_totals([], 150.0, 7.5, 157.5) == []  # no lines is held elsewhere, with its own reason
    bad = [LineItem("a", 100.0, 1, 100.0, "high"), LineItem("b", None, 1, 50.0, "high")]
    assert any("no readable amount" in r for r in check_totals(bad, 150.0, 0, 150.0))


def test_one_missing_line_out_of_three_is_held():
    assert check_totals(L(1200.0, 330.0), 1900.0, 30.53, 1930.53)  # the 370.00 line is missing


# ---- the totals check inside both planners -------------------------------------

def test_both_planners_hold_when_lines_miss_the_total():
    short = qbo_lines()[:2]
    q = plan_bill(qbo_result(), short, QBO_RULES, "USD")
    x = plan_xero_bill(xero_result(), short, XERO_RULES)
    for plan in (q, x):
        assert any("line items add up to 1530.00 but the invoice's net amount is 1900.00" in r
                   for r in plan.hold_reasons)


def test_both_planners_hold_when_subtotal_and_tax_miss_the_total():
    q = plan_bill(qbo_result(total_amount=answer(1999.99)), qbo_lines(), QBO_RULES, "USD")
    x = plan_xero_bill(xero_result(total_amount=answer(1999.99)), xero_lines(), XERO_RULES)
    for plan in (q, x):
        assert any("does not equal total 1999.99" in r for r in plan.hold_reasons)


def test_both_planners_pass_a_matching_invoice():
    assert plan_bill(qbo_result(), qbo_lines(), QBO_RULES, "USD").hold_reasons == []
    assert plan_xero_bill(xero_result(), xero_lines(), XERO_RULES).hold_reasons == []


def test_a_held_mismatch_posts_nothing(qbo, tmp_path):
    p = BillPusher(QBOClient(MemoryStore()), QBO_RULES, review_file=tmp_path / "review.csv",
                   ledger=PostedLedger(tmp_path / "ledger.jsonl"))
    out = p.push(plan_bill(qbo_result(total_amount=answer(1999.99)), qbo_lines(), QBO_RULES, "USD"))
    assert out.status == "held" and qbo.bills == {} and not (tmp_path / "ledger.jsonl").exists()
    assert "does not equal total 1999.99" in (tmp_path / "review.csv").read_text()


# ---- the posted-invoice record on its own --------------------------------------

def test_key_ignores_spacing_and_case_but_not_the_figures():
    base = invoice_key("quickbooks:1", "Summit Ridge IT", "SR-1", "2026-10-28", 1930.53)
    assert base == invoice_key("quickbooks:1", "  summit  ridge it ", "sr-1", "2026-10-28", 1930.53)
    assert base != invoice_key("quickbooks:1", "Summit Ridge IT", "SR-1", "2026-10-28", 1930.54)
    assert base != invoice_key("quickbooks:1", "Summit Ridge IT", "SR-1", "2026-10-29", 1930.53)
    assert base != invoice_key("quickbooks:2", "Summit Ridge IT", "SR-1", "2026-10-28", 1930.53)
    assert base != invoice_key("xero:1", "Summit Ridge IT", "SR-1", "2026-10-28", 1930.53)


def test_ledger_survives_a_new_object_and_is_one_line_per_invoice(tmp_path):
    path = tmp_path / "l.jsonl"
    PostedLedger(path).record("quickbooks:1", "A", "N1", "2026-01-01", 10.0, "quickbooks", "55")
    rec = PostedLedger(path).find("quickbooks:1", "A", "N1", "2026-01-01", 10.0)
    assert rec["record_id"] == "55" and len(path.read_text().splitlines()) == 1
    assert PostedLedger(path).find("quickbooks:1", "A", "N2", "2026-01-01", 10.0) is None


def test_a_damaged_ledger_stops_the_push_instead_of_being_ignored(tmp_path):
    path = tmp_path / "l.jsonl"
    path.write_text('{"key": "x"\n')
    with pytest.raises(RuntimeError, match="not valid JSON"):
        PostedLedger(path).find("quickbooks:1", "A", "N1", "2026-01-01", 10.0)


def test_two_writers_at_once_lose_nothing(tmp_path):
    path = tmp_path / "l.jsonl"
    ledger = PostedLedger(path)
    threads = [threading.Thread(target=ledger.record,
                                args=("quickbooks:1", "A", f"N{i}", "2026-01-01", 10.0, "quickbooks", str(i)))
               for i in range(40)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(path.read_text().splitlines()) == 40
    assert all(ledger.find("quickbooks:1", "A", f"N{i}", "2026-01-01", 10.0) for i in range(40))


# ---- never post twice: QuickBooks ----------------------------------------------

def qpusher(tmp_path, ledger):
    return BillPusher(QBOClient(MemoryStore()), QBO_RULES, review_file=tmp_path / "review.csv", ledger=ledger)


def test_qbo_same_invoice_twice_in_one_run(qbo, tmp_path):
    p = qpusher(tmp_path, PostedLedger(tmp_path / "l.jsonl"))
    plan = plan_bill(qbo_result(), qbo_lines(), QBO_RULES, "USD")
    first, again = p.push(plan), p.push(plan)
    assert (first.status, again.status) == ("created", "duplicate")
    assert len(qbo.bills) == 1 and again.bill_id == first.bill_id
    assert "already posted" in again.reasons[0]


def test_qbo_same_invoice_across_two_runs_even_if_quickbooks_lookup_would_miss_it(qbo, tmp_path):
    path = tmp_path / "l.jsonl"
    first = qpusher(tmp_path, PostedLedger(path)).push(plan_bill(qbo_result(), qbo_lines(), QBO_RULES, "USD"))
    qbo.bills.clear()
    qbo.vendors.clear()  # the remote lookup now sees nothing at all
    again = qpusher(tmp_path, PostedLedger(path)).push(plan_bill(qbo_result(), qbo_lines(), QBO_RULES, "USD"))
    assert first.status == "created" and again.status == "duplicate" and qbo.bills == {}


def test_qbo_retry_after_a_failure_that_did_not_post_is_allowed(qbo, tmp_path):
    path = tmp_path / "l.jsonl"
    qbo.reject_bill = {"Fault": {"Error": [{"Message": "Invalid Reference Id", "Detail": "x", "code": "2500"}],
                                 "type": "ValidationFault"}}
    p = qpusher(tmp_path, PostedLedger(path))
    with pytest.raises(QBOValidationError):
        p.push(plan_bill(qbo_result(), qbo_lines(), QBO_RULES, "USD"))
    assert not path.exists()  # a failed push leaves no record
    qbo.reject_bill = None
    retry = p.push(plan_bill(qbo_result(), qbo_lines(), QBO_RULES, "USD"))
    assert retry.status == "created" and len(qbo.bills) == 1
    assert p.push(plan_bill(qbo_result(), qbo_lines(), QBO_RULES, "USD")).status == "duplicate"


def test_qbo_a_different_invoice_with_a_similar_number_is_posted(qbo, tmp_path):
    p = qpusher(tmp_path, PostedLedger(tmp_path / "l.jsonl"))
    a = p.push(plan_bill(qbo_result(), qbo_lines(), QBO_RULES, "USD"))
    b = p.push(plan_bill(qbo_result(invoice_number=answer("SR-10482A")), qbo_lines(), QBO_RULES, "USD"))
    c = p.push(plan_bill(qbo_result(invoice_number=answer("SR-10483")), qbo_lines(), QBO_RULES, "USD"))
    assert (a.status, b.status, c.status) == ("created", "created", "created") and len(qbo.bills) == 3


def test_qbo_same_supplier_and_number_but_other_total_is_still_stopped_by_the_old_guard(qbo, tmp_path):
    p = qpusher(tmp_path, PostedLedger(tmp_path / "l.jsonl"))
    p.push(plan_bill(qbo_result(), qbo_lines(), QBO_RULES, "USD"))
    revised = qbo_lines()[:2] + [LineItem("Laptop repair (screen replacement)", 380.0, 2, 190.0, "high")]
    out = p.push(plan_bill(qbo_result(subtotal=answer(1910.0), total_amount=answer(1940.53)), revised,
                           QBO_RULES, "USD"))
    assert out.status == "duplicate" and len(qbo.bills) == 1  # ledger key differs; the vendor+number lookup holds


def test_qbo_ledger_is_per_company(qbo, tmp_path):
    ledger = PostedLedger(tmp_path / "l.jsonl")
    ledger.record("quickbooks:another-company", "Summit Ridge IT Services LLC", "SR-10482", "2026-10-28",
                  1930.53, "quickbooks", "9")
    out = qpusher(tmp_path, ledger).push(plan_bill(qbo_result(), qbo_lines(), QBO_RULES, "USD"))
    assert out.status == "created"


def test_qbo_dry_run_never_reads_or_writes_the_record(tmp_path):
    ledger = PostedLedger(tmp_path / "l.jsonl")
    p = BillPusher(None, QBO_RULES, ledger=ledger)
    assert p.push(plan_bill(qbo_result(), qbo_lines(), QBO_RULES, "USD"), dry_run=True).status == "dry-run"
    assert not (tmp_path / "l.jsonl").exists()


# ---- never post twice: Xero ----------------------------------------------------

def xpusher(tmp_path, ledger):
    return XeroBillPusher(XeroClient(xero_store(), sleep=lambda s: None), XERO_RULES,
                          review_file=tmp_path / "review.csv", ledger=ledger)


def test_xero_same_invoice_twice_in_one_run(xero, tmp_path):
    p = xpusher(tmp_path, PostedLedger(tmp_path / "l.jsonl"))
    plan = plan_xero_bill(xero_result(), xero_lines(), XERO_RULES)
    first, again = p.push(plan), p.push(plan)
    assert (first.status, again.status) == ("created", "duplicate")
    assert len(xero.invoices) == 1 and again.invoice_id == first.invoice_id
    assert "already posted" in again.reasons[0]


def test_xero_same_invoice_across_two_runs_even_if_xero_lookup_would_miss_it(xero, tmp_path):
    path = tmp_path / "l.jsonl"
    first = xpusher(tmp_path, PostedLedger(path)).push(plan_xero_bill(xero_result(), xero_lines(), XERO_RULES))
    xero.invoices.clear()
    xero.contacts.clear()
    again = xpusher(tmp_path, PostedLedger(path)).push(plan_xero_bill(xero_result(), xero_lines(), XERO_RULES))
    assert first.status == "created" and again.status == "duplicate" and xero.invoices == {}


def test_xero_retry_after_a_failure_that_did_not_post_is_allowed(xero, tmp_path):
    path = tmp_path / "l.jsonl"
    xero.reject_invoice = {"ErrorNumber": 10, "Type": "ValidationException", "Message": "A validation exception",
                           "Elements": [{"ValidationErrors": [{"Message": "bad"}]}]}
    p = xpusher(tmp_path, PostedLedger(path))
    with pytest.raises(XeroValidationError):
        p.push(plan_xero_bill(xero_result(), xero_lines(), XERO_RULES))
    assert not path.exists()
    xero.reject_invoice = None
    assert p.push(plan_xero_bill(xero_result(), xero_lines(), XERO_RULES)).status == "created"
    assert p.push(plan_xero_bill(xero_result(), xero_lines(), XERO_RULES)).status == "duplicate"
    assert len(xero.invoices) == 1


def test_xero_a_different_invoice_with_a_similar_number_is_posted(xero, tmp_path):
    p = xpusher(tmp_path, PostedLedger(tmp_path / "l.jsonl"))
    outs = [p.push(plan_xero_bill(xero_result(invoice_number=answer(n)), xero_lines(), XERO_RULES))
            for n in ("SR-10482", "SR-10482A", "SR-10483")]
    assert [o.status for o in outs] == ["created"] * 3 and len(xero.invoices) == 3


# ---- through the command lines -------------------------------------------------

def test_qbo_cli_second_run_reports_already_posted_and_writes_the_record(qbo, tmp_path, capsys):
    b = tmp_path / "in.qbo-input.json"
    b.write_text(json.dumps({"extraction": qbo_result().to_dict(), "line_items": [li.to_dict() for li in qbo_lines()]}))
    ledger = tmp_path / "mine.jsonl"
    args = [str(b), "--out-dir", str(tmp_path / "out"), "--ledger", str(ledger)]
    assert qbo_cli.main(args, client=QBOClient(MemoryStore())) == 0
    assert qbo_cli.main(args, client=QBOClient(MemoryStore())) == 0
    text = capsys.readouterr().out
    assert "1 created" in text and "1 duplicate" in text and "already posted" in text and len(qbo.bills) == 1
    assert len(ledger.read_text().splitlines()) == 1


def test_xero_cli_second_run_reports_already_posted_and_writes_the_record(xero, tmp_path, capsys):
    b = tmp_path / "in.xero-input.json"
    b.write_text(json.dumps({"extraction": xero_result().to_dict(),
                             "line_items": [li.to_dict() for li in xero_lines()]}))
    ledger = tmp_path / "mine.jsonl"
    args = [str(b), "--out-dir", str(tmp_path / "out"), "--ledger", str(ledger)]
    assert xero_cli.main(args, client=XeroClient(xero_store())) == 0
    assert xero_cli.main(args, client=XeroClient(xero_store())) == 0
    text = capsys.readouterr().out
    assert "1 created" in text and "1 duplicate" in text and "already posted" in text and len(xero.invoices) == 1
    assert len(ledger.read_text().splitlines()) == 1
