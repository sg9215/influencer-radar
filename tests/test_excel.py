import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

openpyxl = pytest.importorskip("openpyxl")

from radar import db
from radar import vetting as V
from radar.contacts import enrich_run
from radar import narratives as N
from radar.excelout import build_workbook, OUTREACH_STATUSES

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _cfg():
    from radar.config import load
    return load(os.path.join(ROOT, "config.yaml"))


@pytest.fixture
def seeded(tmp_path):
    cfg = _cfg()
    con = db.connect(str(tmp_path / "t.db"))
    run = db.start_run(con, "demo", "Test Client", ["twitter"], 9, cfg)
    db.upsert_author(con, "star_one", "twitter", "https://x/star", 120000,
                     "Political commentary | Maharashtra | collabs: "
                     "biz@star.example")
    db.upsert_author(con, "hindi_voice", "twitter", "https://x/hv", 60000,
                     "समाचार और राजनीति | Uttar Pradesh")
    for i in range(6):
        db.upsert_post(con, run, "twitter", "star_one",
                       "https://x/s%d" % i, "2026-01-0%d" % (2 + i),
                       "BJP development scheme is a great success story",
                       "en", likes=1500, comments=90, shares=60)
        db.upsert_post(con, run, "twitter", "hindi_voice",
                       "https://x/h%d" % i, "2026-01-0%d" % (2 + i),
                       "BJP योजना लाभकारी सफलता", "hi", likes=700,
                       comments=40, shares=25)
    V.vet_run(con, run, cfg)
    enrich_run(con, run, cfg)
    N.build_claims(con, run, cfg)
    return con, run, cfg


def test_workbook_has_all_sheets_and_formatting(tmp_path, seeded):
    con, run, cfg = seeded
    out = str(tmp_path / "report.xlsx")
    build_workbook(con, run, cfg, out)
    wb = openpyxl.load_workbook(out)
    assert wb.sheetnames == ["Run Info", "Influencers", "Narratives & Rumors",
                             "Outreach Pipeline", "Compliance Ledger",
                             "Campaign Report"]

    inf = wb["Influencers"]
    assert inf.cell(row=1, column=1).value == "Handle"
    assert inf.cell(row=2, column=1).value == "star_one"
    assert inf.cell(row=1, column=10).value == "Fit score (0-100)"
    assert inf.cell(row=2, column=13).value == "biz@star.example"
    assert inf.cell(row=2, column=15).value == "high"
    # frozen header + filter
    assert inf.freeze_panes == "A2"
    assert inf.auto_filter.ref and inf.auto_filter.ref.startswith("A1")
    # conditional formatting present
    assert len(inf.conditional_formatting._cf_rules) >= 1

    # outreach dropdown validation
    outr = wb["Outreach Pipeline"]
    formulas = [outr.cell(row=r, column=8).value
                for r in range(2, outr.max_row + 1)]
    assert any(str(f).startswith("=IFERROR(SUMIFS") for f in formulas)
    dvs = list(outr.data_validations.dataValidation)
    assert any("Shortlisted" in (dv.formula1 or "") for dv in dvs)

    comp = wb["Compliance Ledger"]
    comp_dvs = list(comp.data_validations.dataValidation)
    assert any("Y,N" in (dv.formula1 or "") for dv in comp_dvs)
    assert any("Pending" in (dv.formula1 or "") for dv in comp_dvs)

    camp = wb["Campaign Report"]
    formulas = [camp.cell(row=r, column=6).value
                for r in range(1, camp.max_row + 1)]
    fstr = [str(f) for f in formulas if f]
    assert any(f.startswith("=COUNTIF") for f in fstr)
    assert any(f.startswith("=SUMIFS('Outreach Pipeline'") for f in fstr)
    assert any("IFERROR(F8/F6,0)" in f for f in fstr)  # cost per creator
    # state/language breakdowns use COUNTIFS/SUMIFS on Influencers
    all_cells = []
    for row in camp.iter_rows():
        for c in row:
            if isinstance(c.value, str) and c.value.startswith("="):
                all_cells.append(c.value)
    assert any("COUNTIFS(Influencers!G:G" in f for f in all_cells)
    assert any("COUNTIFS(Influencers!F:F" in f for f in all_cells)

    run_info = wb["Run Info"]
    texts = [str(c.value) for row in run_info.iter_rows() for c in row
             if c.value]
    assert any("Test Client" in t for t in texts)
    assert any("read-only" in t for t in texts)
    assert any("NOT legal" in t or "bookkeeping" in t for t in texts)
    con.close()


def test_outreach_pipeline_seeded_for_good_candidates(tmp_path, seeded):
    con, run, cfg = seeded
    out = str(tmp_path / "report.xlsx")
    build_workbook(con, run, cfg, out)
    wb = openpyxl.load_workbook(out)
    outr = wb["Outreach Pipeline"]
    handles = [outr.cell(row=r, column=1).value
               for r in range(2, outr.max_row + 1)]
    assert "star_one" in handles  # fit >= 50 gets a pipeline row
    statuses = [outr.cell(row=r, column=3).value
                for r in range(2, outr.max_row + 1)]
    assert all(s in OUTREACH_STATUSES for s in statuses if s)
    con.close()


def test_campaign_report_states_use_self_stated(tmp_path, seeded):
    con, run, cfg = seeded
    out = str(tmp_path / "report.xlsx")
    build_workbook(con, run, cfg, out)
    wb = openpyxl.load_workbook(out)
    camp = wb["Campaign Report"]
    vals = [str(c.value) for row in camp.iter_rows() for c in row if c.value]
    assert "Maharashtra" in vals and "Uttar Pradesh" in vals
    con.close()
