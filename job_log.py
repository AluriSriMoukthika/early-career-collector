#!/usr/bin/env python3
"""Log of every role that was sent to you, with its job description (JD).

Files in the repo's main folder:
  job_postings.csv   one row per posting ever sent in an alert (sections 1-5). Updated by every check.
  job_postings.xlsx  the same data as an Excel workbook (filters, frozen header, clickable links).
                     Rebuilt by the 8 PM check (and whenever it is missing), so the repo doesn't grow 5x a day.

JD columns:
  jd_status  saved | expired | not available | pending
  job_description  full posting text (Excel caps a cell at 32,767 characters; the CSV keeps all of it)

Postings sent before 2026-12-02 were rebuilt from the saved alert reports; their descriptions are fetched
afterwards, a batch per check, newest first. A posting that has been taken down is marked 'expired' and keeps
what the alert showed (experience, education, work authorization, skills found).

Usage:  python job_log.py rebuild     # build/refresh job_postings.csv from reports/*.csv (keeps saved JDs)
        python job_log.py fetch [N]   # fetch up to N missing descriptions (default 150)
        python job_log.py xlsx        # write job_postings.xlsx
        python job_log.py daily       # write daily_jds/JDs_<date>.csv for every day since DAILY_START
"""
import csv, datetime as dt, glob, html, json, re, sys, time, urllib.error, zipfile
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent
LOG_CSV = ROOT / "job_postings.csv"
LOG_XLSX = ROOT / "job_postings.xlsx"
DAILY_DIR = ROOT / "daily_jds"          # daily_jds/JDs_YYYY-MM-DD.csv: roles sent that day whose description was saved
DAILY_START = "2026-12-21"              # first day with a daily file (user request 2026-12-21)
REPORTS = ROOT / "reports"
FETCH_PER_RUN = 150         # missing descriptions fetched per check
FETCH_MINUTES = 6           # ... or until this much time has passed
XLSX_CELL_MAX = 32000
WORKDAY_PER_RUN = 40        # Workday descriptions per check (Workday rate-limits); the rest wait for the next check
MAX_ATTEMPTS = 3            # a link that fails this many checks in a row is marked 'not available' 

COLUMNS = ["date_sent", "alert_section", "company", "title", "location", "region", "employment_type", "level",
           "category", "experience", "education", "work_authorization", "posted_date", "apply_url",
           "why_it_matches", "review_reason", "jd_status", "jd_fetched", "jd_attempts", "job_description"]
SECTION = {"CONFIRMED": "Confirmed", "REVIEW": "Needs review", "OTHER_SOFTWARE": "Other software"}
csv.field_size_limit(10 ** 8)


# ---------------------------------------------------------------- keys / io
def url_key(url):
    from ats_collector import url_key as k
    return k(url)

def load():
    if not LOG_CSV.exists():
        return []
    with open(LOG_CSV, encoding="utf-8", newline="") as f:
        return [{c: r.get(c, "") or "" for c in COLUMNS} for r in csv.DictReader(f)]

def save(rows):
    rows.sort(key=lambda r: (r["date_sent"], r["company"].lower(), r["title"].lower()), reverse=True)
    tmp = LOG_CSV.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore"); w.writeheader(); w.writerows(rows)
    tmp.replace(LOG_CSV)

def _stamp_to_sent(stamp):
    m = re.match(r"(\d{4}-\d{2}-\d{2})(?:_(\d{2})(\d{2}))?", stamp)
    return f"{m.group(1)} {m.group(2) or '08'}:{m.group(3) or '00'}" if m else stamp

def _merge(rows, new_rows):
    """Add new_rows; one row per posting (same apply link). Extra cities are merged into the location."""
    idx = {url_key(r["apply_url"]) or (r["company"], r["title"]): r for r in rows}
    added = 0
    for n in new_rows:
        k = url_key(n["apply_url"]) or (n["company"], n["title"])
        old = idx.get(k)
        if old is None:
            idx[k] = n; rows.append(n); added += 1
            continue
        if n["location"] and n["location"] not in old["location"]:
            old["location"] = f"{old['location']}; {n['location']}" if old["location"] else n["location"]
        if n["job_description"] and old["jd_status"] != "saved":
            for c in ("jd_status", "jd_fetched", "job_description"):
                old[c] = n[c]
        old["date_sent"] = min(old["date_sent"], n["date_sent"])      # first time it was sent
    return added


# ---------------------------------------------------------------- rows from a run / from old reports
def row_from(r, sent, jd=None):
    jd = (jd or "").strip()
    return {
        "date_sent": sent, "alert_section": SECTION.get(r.get("status", ""), r.get("status", "")),
        "company": r.get("company", ""), "title": (r.get("title") or "").strip(), "location": r.get("location", ""),
        "region": r.get("region", ""), "employment_type": r.get("employment", ""), "level": r.get("type", ""),
        "category": r.get("category", ""), "experience": r.get("experience", ""), "education": r.get("education", ""),
        "work_authorization": r.get("work_auth", ""), "posted_date": r.get("posted", ""), "apply_url": r.get("url", ""),
        "why_it_matches": r.get("match", ""), "review_reason": r.get("reason", "") if r.get("status") != "CONFIRMED" else "",
        "jd_status": "saved" if jd else "pending", "jd_fetched": dt.date.today().isoformat() if jd else "",
        "job_description": jd,
    }

def rebuild():
    """Create/refresh the log from every alert report (reports/*.csv), keeping descriptions already saved."""
    rows = load()
    new = []
    for f in sorted(glob.glob(str(REPORTS / "*.csv"))):
        if f.endswith(("-baseline.csv", "-unclassified.csv")):
            continue
        sent = _stamp_to_sent(Path(f).stem)
        with open(f, encoding="utf-8", newline="") as fh:
            for r in csv.DictReader(fh):
                if r.get("status") in SECTION:
                    new.append(row_from(r, sent))
    added = _merge(rows, new)
    save(rows)
    return added, len(rows)

def record_run(res):
    """Called by the collector after each check: add the roles it sent, with the description it already read."""
    rows = load()
    before = {url_key(r["apply_url"]) or (r["company"], r["title"]) for r in rows}
    if not rows and any(REPORTS.glob("*.csv")):
        rebuild(); rows = load()                       # first time: start from every earlier alert report
    sent = _stamp_to_sent(res["stamp"])
    new = []
    for bucket, status in (("new", "CONFIRMED"), ("review", "REVIEW"), ("other_swe", "OTHER_SOFTWARE")):
        for r in res.get(bucket, []):
            new.append(row_from(dict(r, status=status), sent, r.get("jd")))
    _merge(rows, new)
    added = len({url_key(r["apply_url"]) or (r["company"], r["title"]) for r in rows} - before)
    save(rows)
    filled = fetch_missing()
    write_daily()
    if res["stamp"].endswith("_2000") or not LOG_XLSX.exists():
        write_xlsx()
    return added, filled


def write_daily(rows=None):
    """One CSV per day (date the alert was sent), holding that day's roles whose description was saved.
    Rewritten each check, so a description filled in later also lands in its day's file. Returns files written."""
    rows = load() if rows is None else rows
    days = {}
    for r in rows:
        d = r["date_sent"][:10]
        if d >= DAILY_START and r["jd_status"] == "saved":
            days.setdefault(d, []).append(r)
    DAILY_DIR.mkdir(parents=True, exist_ok=True)
    for d, rs in days.items():
        rs.sort(key=lambda r: (r["date_sent"], r["company"].lower(), r["title"].lower()))
        path = DAILY_DIR / f"JDs_{d}.csv"
        tmp = path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8-sig", newline="") as f:      # utf-8-sig: Excel shows accents correctly
            w = csv.DictWriter(f, fieldnames=COLUMNS, extrasaction="ignore"); w.writeheader(); w.writerows(rs)
        tmp.replace(path)
    return len(days)


# ---------------------------------------------------------------- fetching a description from its apply link
def _text(s):
    s = re.sub(r"(?i)<\s*(br|/p|/li|/h\d|/div)\s*/?>", "\n", html.unescape(s or ""))
    s = re.sub(r"(?i)<\s*li[^>]*>", "• ", s)
    s = html.unescape(re.sub(r"<[^>]+>", " ", s))
    s = re.sub(r"[ \t ]+", " ", s)
    return re.sub(r"\n\s*\n+", "\n\n", s).strip()

_ashby_cache = {}

def fetch_jd(url, http_json):
    """Return (status, text). status: saved | expired | not available."""
    u = (url or "").strip()
    try:
        m = re.search(r"greenhouse\.io/([^/?#]+)/jobs/(\d+)", u)
        if m:
            j = http_json(f"https://boards-api.greenhouse.io/v1/boards/{m.group(1)}/jobs/{m.group(2)}", timeout=30, retries=1)
            return "saved", _text(j.get("content", ""))
        m = re.search(r"jobs\.lever\.co/([^/?#]+)/([0-9a-f-]{36})", u)
        if m:
            j = http_json(f"https://api.lever.co/v0/postings/{m.group(1)}/{m.group(2)}", timeout=30, retries=1)
            parts = [j.get("descriptionPlain", "")]
            for l in j.get("lists") or []:
                parts.append(l.get("text", "") + "\n" + _text(l.get("content", "")))
            parts.append(j.get("additionalPlain", ""))
            return "saved", "\n\n".join(p for p in parts if p).strip()
        m = re.search(r"jobs\.ashbyhq\.com/([^/?#]+)/([0-9a-f-]{36})", u)
        if m:
            slug, jid = m.group(1), m.group(2)
            if slug not in _ashby_cache:
                _ashby_cache[slug] = {p["id"]: p for p in http_json(
                    f"https://api.ashbyhq.com/posting-api/job-board/{slug}", timeout=40, retries=1).get("jobs", [])}
            p = _ashby_cache[slug].get(jid)
            return ("saved", p.get("descriptionPlain") or _text(p.get("descriptionHtml", ""))) if p else ("expired", "")
        m = re.search(r"jobs\.smartrecruiters\.com/([^/?#]+)/(\d+)", u)
        if m:
            j = http_json(f"https://api.smartrecruiters.com/v1/companies/{m.group(1)}/postings/{m.group(2)}", timeout=30, retries=1)
            secs = (j.get("jobAd") or {}).get("sections") or {}
            return "saved", "\n\n".join(_text((secs.get(k) or {}).get("text", ""))
                                        for k in ("companyDescription", "jobDescription", "qualifications", "additionalInformation")).strip()
        m = re.search(r"https?://(([^./]+)\.wd\d+\.myworkdayjobs\.com)/(?:[a-z]{2}-[A-Z]{2}/)?([^/]+)(/job/[^?#]+)", u)
        if m:
            host, tenant, site, path = m.groups()
            j = http_json(f"https://{host}/wday/cxs/{tenant}/{site}{path}", timeout=30, retries=1)
            return "saved", _text((j.get("jobPostingInfo") or {}).get("jobDescription", ""))
    except urllib.error.HTTPError as e:
        if e.code in (404, 410):
            return "expired", ""
        raise
    return "not available", ""

def fetch_missing(limit=None, minutes=None):
    """Fill in descriptions for logged postings that don't have one yet. Never raises.

    Order (2026-12-17 fix - the catch-up had stalled behind the same failing Workday links every check):
    links tried fewer times first, then non-Workday links (fast, reliable), then newest first.
    At most WORKDAY_PER_RUN Workday links per check, and none after Workday's first refusal.
    A link that fails MAX_ATTEMPTS checks is marked 'not available' so it stops blocking the queue.
    """
    limit = FETCH_PER_RUN if limit is None else limit
    minutes = FETCH_MINUTES if minutes is None else minutes
    from ats_collector import http_json, RateLimited
    rows = load()
    todo = [r for r in rows if r["jd_status"] in ("pending", "")]
    todo.sort(key=lambda r: r["date_sent"], reverse=True)                       # newest first ...
    todo.sort(key=lambda r: (int(r.get("jd_attempts") or 0), "myworkdayjobs.com" in r["apply_url"]))   # ... within these
    t0, done, wd_used, wd_blocked = time.monotonic(), 0, 0, False
    for r in todo:
        if done >= limit or time.monotonic() - t0 > minutes * 60:
            break
        wd = "myworkdayjobs.com" in r["apply_url"]
        if wd and (wd_blocked or wd_used >= WORKDAY_PER_RUN):
            continue
        wd_used += wd
        try:
            status, text = fetch_jd(r["apply_url"], http_json)
        except RateLimited:
            wd_blocked = wd_blocked or wd                  # site said slow down: not the link's fault, no attempt counted
            continue
        except Exception as e:                             # broken/unsupported link or network trouble
            n = int(r.get("jd_attempts") or 0) + 1
            r["jd_attempts"] = str(n)
            if n >= MAX_ATTEMPTS:
                r.update(jd_status="not available", jd_fetched=dt.date.today().isoformat())
            print(f"job_log: could not fetch {r['apply_url'][:80]} (try {n}): {str(e)[:120]}")
            continue
        if status == "saved" and not text:
            status = "not available"
        r.update(jd_status=status, jd_fetched=dt.date.today().isoformat(), job_description=text)
        done += 1
    save(rows)
    return done


# ---------------------------------------------------------------- Excel (no extra packages)
def _col(i):
    s = ""
    while True:
        i, r = divmod(i, 26); s = chr(65 + r) + s
        if i == 0:
            return s
        i -= 1

_BAD_XML = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")

def write_xlsx(rows=None, path=None):
    rows = load() if rows is None else rows
    path = LOG_XLSX if path is None else path
    widths = {"date_sent": 16, "alert_section": 14, "company": 24, "title": 42, "location": 28, "region": 14,
              "employment_type": 12, "level": 16, "category": 20, "experience": 12, "education": 18,
              "work_authorization": 30, "posted_date": 12, "apply_url": 40, "why_it_matches": 40,
              "review_reason": 30, "jd_status": 12, "jd_fetched": 12, "job_description": 80}
    def cell(ref, v, style=0):
        v = _BAD_XML.sub("", str(v or ""))[:XLSX_CELL_MAX]
        return f'<c r="{ref}" t="inlineStr" s="{style}"><is><t xml:space="preserve">{escape(v)}</t></is></c>'
    out = ['<row r="1">' + "".join(cell(f"{_col(i)}1", c.replace("_", " ").title(), 1) for i, c in enumerate(COLUMNS)) + "</row>"]
    links = []
    for n, r in enumerate(rows, start=2):
        out.append(f'<row r="{n}">' + "".join(cell(f"{_col(i)}{n}", r.get(c, ""), 3 if c == "apply_url" else 2)
                                              for i, c in enumerate(COLUMNS)) + "</row>")
        if r.get("apply_url", "").startswith("http"):
            links.append((f"{_col(COLUMNS.index('apply_url'))}{n}", r["apply_url"]))
    last = f"{_col(len(COLUMNS) - 1)}{max(1, len(rows) + 1)}"
    cols = "".join(f'<col min="{i + 1}" max="{i + 1}" width="{widths.get(c, 15)}" customWidth="1"/>' for i, c in enumerate(COLUMNS))
    hl = "".join(f'<hyperlink ref="{ref}" r:id="rId{k + 1}"/>' for k, (ref, _) in enumerate(links))
    sheet = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
             '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
             'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
             '<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
             '</sheetView></sheetViews><sheetFormatPr defaultRowHeight="15"/>'
             f'<cols>{cols}</cols><sheetData>{"".join(out)}</sheetData><autoFilter ref="A1:{last}"/>'
             + (f"<hyperlinks>{hl}</hyperlinks>" if hl else "") + "</worksheet>")
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            + "".join(f'<Relationship Id="rId{k + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink" '
                      f'Target="{escape(u, {chr(34): "&quot;"})}" TargetMode="External"/>' for k, (_, u) in enumerate(links))
            + "</Relationships>")
    styles = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
              '<fonts count="3"><font><sz val="11"/><name val="Calibri"/></font><font><b/><sz val="11"/><name val="Calibri"/></font>'
              '<font><u/><sz val="11"/><color rgb="FF0563C1"/><name val="Calibri"/></font></fonts>'
              '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
              '<fill><patternFill patternType="solid"><fgColor rgb="FFDDEBF7"/><bgColor indexed="64"/></patternFill></fill></fills>'
              '<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>'
              '<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
              '<cellXfs count="4"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>'
              '<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/>'
              '<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="top"/></xf>'
              '<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1" applyAlignment="1"><alignment vertical="top"/></xf></cellXfs>'
              '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>')
    files = {
        "[Content_Types].xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/></Types>',
        "_rels/.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            '<sheets><sheet name="Job postings" sheetId="1" r:id="rId1"/></sheets>'
            '<definedNames><definedName name="_xlnm._FilterDatabase" localSheetId="0" hidden="1">'
            f"'Job postings'!$A$1:${_col(len(COLUMNS) - 1)}${max(1, len(rows) + 1)}</definedName></definedNames></workbook>",
        "xl/_rels/workbook.xml.rels": '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": sheet,
        "xl/worksheets/_rels/sheet1.xml.rels": rels,
        "xl/styles.xml": styles,
    }
    tmp = Path(str(path) + ".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in files.items():
            z.writestr(name, data)
    tmp.replace(path)
    return len(rows)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "rebuild"
    if cmd == "rebuild":
        print("added %d, total %d" % rebuild()); write_xlsx()
    elif cmd == "fetch":
        print("descriptions fetched:", fetch_missing(int(sys.argv[2]) if len(sys.argv) > 2 else None, 40)); write_xlsx()
    elif cmd == "daily":
        print("daily files:", write_daily())
    elif cmd == "xlsx":
        print("rows:", write_xlsx())
    else:
        sys.exit(__doc__)
