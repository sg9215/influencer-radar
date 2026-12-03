"""Excel workbook output (openpyxl): one workbook per run, six sheets.

1 Run Info           - config, date, working platforms, request counts, disclaimer
2 Influencers        - the vetted shortlist with fit scores and risk flags
3 Narratives & Rumors- claim ledger with statuses and sources
4 Outreach Pipeline  - status dropdowns, owners, follow-ups
5 Compliance Ledger  - deliverables, payments, disclosure tracking
6 Campaign Report    - reach / cost / deliverables by state and language, formulas

Formatting: frozen headers, auto-filters, data-validation dropdowns,
conditional formatting for risk flags, missing disclosures and overdue
follow-ups. The compliance sheet is a BOOKKEEPING aid only - it does not
constitute legal or election-law compliance advice.
"""
import json

try:
    import openpyxl
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    from openpyxl.formatting.rule import FormulaRule
except ImportError:  # pragma: no cover
    openpyxl = None

from . import DISCLAIMER

HEAD_FILL = PatternFill("solid", fgColor="1F4E79")
HEAD_FONT = Font(color="FFFFFF", bold=True)
RISK_FILL = PatternFill("solid", fgColor="F8CBAD")
WARN_FILL = PatternFill("solid", fgColor="FFE699")
OK_FILL = PatternFill("solid", fgColor="C6E0B4")

OUTREACH_STATUSES = ["Shortlisted", "Contacted", "Replied", "Negotiating",
                     "Confirmed", "Declined"]
PAYMENT_STATUSES = ["Pending", "Invoice received", "Part paid", "Paid",
                    "Refunded", "Cancelled"]
YESNO = ["Y", "N"]

INFLUENCER_HEADERS = [
    "Handle", "Platform", "Profile URL", "Followers", "Engagement rate",
    "Language", "State (self-stated)", "Niche", "Stance (automated estimate)",
    "Fit score (0-100)", "Risk flags", "Paid-collab ready",
    "Public business contact", "Contact source URL", "Contact confidence",
    "Excluded",
]

NARRATIVE_HEADERS = ["Claim ID", "Summary", "Status", "Source URLs",
                     "First seen", "Last seen", "Volume", "Velocity",
                     "Sentiment (estimate)", "Platforms", "Languages",
                     "States"]

OUTREACH_HEADERS = ["Handle", "Platform", "Status", "Owner",
                    "Last contact date", "Next follow-up", "Notes",
                    "Followers (auto)"]

COMPLIANCE_HEADERS = ["Influencer handle", "Platform", "Deliverable",
                      "Post URL", "Amount", "Currency", "Payment status",
                      "Paid-promotion disclosure present (Y/N)",
                      "Disclosure checked date", "Notes"]


def _style_header(ws, row, ncols):
    for c in range(1, ncols + 1):
        cell = ws.cell(row=row, column=c)
        cell.fill = HEAD_FILL
        cell.font = HEAD_FONT
        cell.alignment = Alignment(vertical="center")
    # NOTE: freeze_panes must be a string; passing ws.cell(...) would
    # instantiate the first data cell and shift appends down a row.
    ws.freeze_panes = "A%d" % (row + 1)


def _autofilter(ws, row, ncols, nrows):
    if nrows > 0:
        ws.auto_filter.ref = "A%d:%s%d" % (
            row, get_column_letter(ncols), row + nrows)


def _set_widths(ws, widths):
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _risk_text(flags):
    return "; ".join(flags) if flags else ""


def build_workbook(con, run_id, cfg, path):
    """Build the six-sheet workbook for a run. Returns path."""
    if openpyxl is None:
        raise RuntimeError(
            "openpyxl is not installed. Fix: pip install openpyxl")
    wb = openpyxl.Workbook()

    run = con.execute("SELECT * FROM runs WHERE id = ?",
                      (run_id,)).fetchone()
    influencers = [dict(r) for r in con.execute(
        "SELECT * FROM influencers WHERE run_id = ? ORDER BY fit_score DESC,"
        " followers DESC", (run_id,))]
    claims = [dict(r) for r in con.execute(
        "SELECT * FROM claims ORDER BY volume DESC")]
    outreach = [dict(r) for r in con.execute(
        "SELECT * FROM outreach")]
    compliance = [dict(r) for r in con.execute(
        "SELECT * FROM compliance")]

    _sheet_run_info(wb.active, run, cfg)
    _sheet_influencers(wb.create_sheet("Influencers"), influencers)
    _sheet_narratives(wb.create_sheet("Narratives & Rumors"), claims)
    _sheet_outreach(wb.create_sheet("Outreach Pipeline"), outreach,
                    influencers)
    _sheet_compliance(wb.create_sheet("Compliance Ledger"), compliance,
                      influencers)
    _sheet_campaign(wb.create_sheet("Campaign Report"), influencers,
                    compliance, cfg)
    wb.save(path)
    return path


def _sheet_run_info(ws, run, cfg):
    ws.title = "Run Info"
    _set_widths(ws, [30, 70])
    rows = [
        ("Influencer Radar - Run Info", ""),
        ("Client", run["client"] or cfg["client"]["name"]),
        ("Run date", run["started_at"]),
        ("Mode", run["mode"]),
        ("Platforms working", ", ".join(json.loads(
            run["platforms_working"] or "[]")) or "n/a"),
        ("Request count (agent-reach calls)", run["request_count"]),
        ("Time window (days)", cfg["collection"]["time_window_days"]),
        ("Min followers", cfg["collection"]["min_followers"]),
        ("Retention (days)", cfg["privacy"]["data_retention_days"]),
        ("Languages", ", ".join(cfg["languages"])),
        ("States filter", ", ".join(cfg.get("states") or []) or "all"),
        ("Fit-score weights", json.dumps(cfg["scoring"]["weights"])),
        ("Data basis", "Public posts and profiles collected via read-only "
         "agent-reach operations only"),
        ("Disclaimer", DISCLAIMER),
        ("Compliance note", "The Compliance Ledger sheet is a bookkeeping "
         "aid. It is NOT legal or election-expenditure compliance advice; "
         "the finance/legal team must verify obligations themselves."),
    ]
    for i, (k, v) in enumerate(rows, 1):
        ws.cell(row=i, column=1, value=k).font = Font(bold=True)
        ws.cell(row=i, column=2, value=v)
    ws.cell(row=1, column=1).fill = HEAD_FILL
    ws.cell(row=1, column=1).font = HEAD_FONT
    ws.cell(row=1, column=2).fill = HEAD_FILL


def _sheet_influencers(ws, rows):
    ncols = len(INFLUENCER_HEADERS)
    ws.append(INFLUENCER_HEADERS)
    _style_header(ws, 1, ncols)
    for inf in rows:
        risk = json.loads(inf["risk_flags"] or "{\"flags\": []}")
        flags = risk.get("flags", []) if isinstance(risk, dict) else risk
        ws.append([
            inf["handle"], inf["platform"], inf["profile_url"],
            inf["followers"], inf["engagement_rate"], inf["language"],
            inf["state"], inf["niche"], inf["stance"], inf["fit_score"],
            _risk_text(flags), "Y" if inf["collab_ready"] else "N",
            inf["contact_value"], inf["contact_source"],
            inf["contact_confidence"], "Y" if inf["excluded"] else "N",
        ])
    nrows = len(rows)
    _autofilter(ws, 1, ncols, nrows)
    _set_widths(ws, [16, 10, 28, 10, 13, 9, 14, 12, 14, 11, 40, 10, 30, 28,
                     11, 9])
    # conditional formatting: any risk flag or excluded -> orange row flag
    if nrows:
        rng = "A2:P%d" % (nrows + 1)
        ws.conditional_formatting.add(rng, FormulaRule(
            formula=['LEN($K2)>0'], fill=RISK_FILL, stopIfTrue=False))
        ws.conditional_formatting.add(rng, FormulaRule(
            formula=['$P2="Y"'], fill=RISK_FILL, stopIfTrue=False))
        ws.conditional_formatting.add(rng, FormulaRule(
            formula=['AND($P2="N",$J2>=70)'], fill=OK_FILL, stopIfTrue=False))


def _sheet_narratives(ws, rows):
    ncols = len(NARRATIVE_HEADERS)
    ws.append(NARRATIVE_HEADERS)
    _style_header(ws, 1, ncols)
    for c in rows:
        ws.append([
            c["claim_uid"], c["summary"], c["status"],
            "\n".join(json.loads(c["sources_json"] or "[]"))[:900],
            c["first_seen"], c["last_seen"], c["volume"], c["velocity"],
            c["sentiment"], c["platforms"], c["languages"], c["states"],
        ])
    nrows = len(rows)
    _autofilter(ws, 1, ncols, nrows)
    _set_widths(ws, [10, 46, 11, 44, 11, 11, 8, 9, 14, 12, 10, 14])
    if nrows:
        rng = "A2:L%d" % (nrows + 1)
        ws.conditional_formatting.add(rng, FormulaRule(
            formula=['OR($C2="disputed",$C2="unverified")'],
            fill=WARN_FILL, stopIfTrue=False))
        ws.conditional_formatting.add(rng, FormulaRule(
            formula=['$C2="verified"'], fill=OK_FILL, stopIfTrue=False))


def _sheet_outreach(ws, rows, influencers):
    ncols = len(OUTREACH_HEADERS)
    ws.append(OUTREACH_HEADERS)
    _style_header(ws, 1, ncols)
    known = {(i["handle"], i["platform"]) for i in influencers
             if not i["excluded"]}
    listed = set()

    def _add(handle, platform, status, owner, last, nxt, notes):
        r = ws.max_row + 1
        ws.append([handle, platform, status, owner, last, nxt, notes,
                   "=IFERROR(SUMIFS(Influencers!D:D,Influencers!A:A,A%d,"
                   "Influencers!B:B,B%d),0)" % (r, r)])

    for o in rows:
        _add(o["handle"], o["platform"], o["status"], o["owner"],
             o["last_contact_date"], o["next_followup"], o["notes"])
        listed.add((o["handle"], o["platform"]))
    # pre-seed pipeline rows for fresh, non-excluded influencers
    for i in influencers:
        key = (i["handle"], i["platform"])
        if key not in listed and key in known and i["fit_score"] >= 50:
            _add(i["handle"], i["platform"], "Shortlisted", "", "",
                 "", "")
    nrows = ws.max_row - 1
    _autofilter(ws, 1, ncols, nrows)
    _set_widths(ws, [16, 10, 13, 12, 15, 14, 36, 14])
    dv = DataValidation(type="list", formula1='"%s"' % ",".join(
        OUTREACH_STATUSES), allow_blank=True, showDropDown=False)
    dv.error = "Pick one of the pipeline statuses"
    dv.errorTitle = "Invalid status"
    ws.add_data_validation(dv)
    dv.add("C2:C%d" % max(nrows + 1, 2))
    if nrows:
        rng = "A2:G%d" % (nrows + 1)
        ws.conditional_formatting.add(rng, FormulaRule(
            formula=['AND(LEN($F2)>0,$F2<TODAY(),$C2<>"Confirmed",'
                     '$C2<>"Declined")'],
            fill=WARN_FILL, stopIfTrue=False))
        ws.conditional_formatting.add(rng, FormulaRule(
            formula=['$C2="Declined"'], fill=RISK_FILL, stopIfTrue=False))
        ws.conditional_formatting.add(rng, FormulaRule(
            formula=['$C2="Confirmed"'], fill=OK_FILL, stopIfTrue=False))


def _sheet_compliance(ws, rows, influencers):
    ncols = len(COMPLIANCE_HEADERS)
    ws.append(COMPLIANCE_HEADERS)
    _style_header(ws, 1, ncols)
    for c in rows:
        ws.append([c["handle"], c["platform"], c["deliverable"],
                   c["post_url"], c["amount"], c["currency"],
                   c["payment_status"], c["disclosure_present"],
                   c["disclosure_checked_date"], c["notes"]])
    nrows = max(ws.max_row - 1, 0)
    _autofilter(ws, 1, ncols, nrows)
    _set_widths(ws, [16, 10, 18, 34, 10, 9, 15, 16, 14, 30])
    dv_pay = DataValidation(type="list", formula1='"%s"' % ",".join(
        PAYMENT_STATUSES), allow_blank=True, showDropDown=False)
    dv_yn = DataValidation(type="list", formula1='"Y,N"', allow_blank=True,
                           showDropDown=False)
    ws.add_data_validation(dv_pay)
    ws.add_data_validation(dv_yn)
    dv_pay.add("G2:G%d" % max(nrows + 1, 2))
    dv_yn.add("H2:H%d" % max(nrows + 1, 2))
    if nrows:
        rng = "A2:J%d" % (nrows + 1)
        # a paid deliverable without visible disclosure is the biggest risk
        ws.conditional_formatting.add(rng, FormulaRule(
            formula=['AND($E2>0,$H2<>"Y")'], fill=RISK_FILL,
            stopIfTrue=False))
        ws.conditional_formatting.add(rng, FormulaRule(
            formula=['AND($E2>0,$H2="Y")'], fill=OK_FILL, stopIfTrue=False))


def _sheet_campaign(ws, influencers, compliance, cfg):
    """Reach / cost / deliverables with live Excel formulas."""
    _set_widths(ws, [26, 16, 16, 16, 16, 16])
    ws.cell(row=1, column=1, value="Campaign Report - %s" %
            cfg["client"]["name"]).font = Font(bold=True, size=13)
    ws.cell(row=2, column=1,
            value="All numbers are formulas over the other sheets - they "
                  "update as the team edits.").font = Font(italic=True)

    excluded = [i for i in influencers if not i["excluded"]]
    confirmed_label = "Confirmed"
    r = 4
    summary = [
        ("Total shortlisted (not excluded)", "=COUNTIF(Influencers!P:P,\"N\")"),
        ("Followers of shortlisted (reach)",
         "=SUMIF(Influencers!P:P,\"N\",Influencers!D:D)"),
        ("Confirmed creators", '=COUNTIF(\'Outreach Pipeline\'!C:C,"%s")'
         % confirmed_label),
        ("Confirmed reach",
         "=SUMIFS('Outreach Pipeline'!H:H,'Outreach Pipeline'!C:C,"
         "\"%s\")" % confirmed_label),
        ("Total budget (enter manually)", 0),
        ("Cost per confirmed creator", "=IFERROR(F8/F6,0)"),
        ("Cost per 1000 reach (confirmed)",
         "=IFERROR(F8/F7*1000,0)"),
        ("Deliverables recorded",
         "=COUNTA('Compliance Ledger'!C2:C1000)"),
        ("Deliverables with disclosure verified",
         "=COUNTIFS('Compliance Ledger'!E:E,\">0\","
         "'Compliance Ledger'!H:H,\"Y\")"),
        ("Amount committed", "=SUM('Compliance Ledger'!E:E)"),
        ("Amount paid", "=SUMIF('Compliance Ledger'!G:G,\"Paid\","
         "'Compliance Ledger'!E:E)"),
    ]
    for label, value in summary:
        ws.cell(row=r, column=1, value=label).font = Font(bold=True)
        if isinstance(value, str) and value.startswith("="):
            ws.cell(row=r, column=6, value=value)
        else:
            ws.cell(row=r, column=6, value=value)
        r += 1
    # note: F8/F6/F7 refer to the rows written above (reach/creators/budget)

    r += 1
    ws.cell(row=r, column=1, value="By state (self-stated only)"
            ).font = Font(bold=True, size=12)
    r += 1
    ws.cell(row=r, column=1, value="State")
    ws.cell(row=r, column=2, value="Creators")
    ws.cell(row=r, column=3, value="Reach")
    ws.cell(row=r, column=4, value="Fit avg")
    _style_header(ws, r, 4)
    header_row = r
    states = sorted({i["state"] for i in excluded if i["state"]})
    r += 1
    for st in states:
        ws.cell(row=r, column=1, value=st)
        ws.cell(row=r, column=2,
                value='=COUNTIFS(Influencers!G:G,"%s",Influencers!P:P,"N")'
                % st)
        ws.cell(row=r, column=3,
                value='=SUMIFS(Influencers!D:D,Influencers!G:G,"%s",'
                      'Influencers!P:P,"N")' % st)
        ws.cell(row=r, column=4,
                value='=IFERROR(AVERAGEIFS(Influencers!J:J,Influencers!G:G,'
                      '"%s",Influencers!P:P,"N"),0)' % st)
        r += 1
    if states:
        pass  # per-state rows are live formulas already

    r += 1
    ws.cell(row=r, column=1, value="By language").font = Font(
        bold=True, size=12)
    r += 1
    ws.cell(row=r, column=1, value="Language")
    ws.cell(row=r, column=2, value="Creators")
    ws.cell(row=r, column=3, value="Reach")
    _style_header(ws, r, 3)
    langs = sorted({i["language"] for i in excluded})
    r += 1
    for lang in langs:
        ws.cell(row=r, column=1, value=lang)
        ws.cell(row=r, column=2,
                value='=COUNTIFS(Influencers!F:F,"%s",Influencers!P:P,"N")'
                % lang)
        ws.cell(row=r, column=3,
                value='=SUMIFS(Influencers!D:D,Influencers!F:F,"%s",'
                      'Influencers!P:P,"N")' % lang)
        r += 1
    r += 1
    ws.cell(row=r, column=1,
            value="Reminder: every paid post must carry a clear paid-"
                  "partnership disclosure. Check the Compliance Ledger sheet."
            ).font = Font(italic=True)
