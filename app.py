"""Job Tracker - paste a job link, free extraction (no API keys), saves to Excel, dashboard in browser."""
import os, threading
from datetime import date, timedelta
import io
from flask import Flask, jsonify, request, send_file, send_from_directory
from openpyxl import load_workbook
import requests
import extract

XLSX = os.environ.get("JOB_XLSX", os.path.join(os.path.dirname(os.path.abspath(__file__)), "job-applications-tracker.xlsx"))
STATUSES = ["To Apply","Applied","Screening","Interview","Offer","Rejected","Withdrawn","No Response"]
COLS = ["id","added","company","role","url","location","salary","source","status","applied","followup","contact","resume","notes","apply"]
lock = threading.Lock()

def ensure_workbook():
    """Create an empty tracker workbook on first run."""
    if os.path.exists(XLSX): return
    from openpyxl import Workbook
    wb = Workbook(); ws = wb.active; ws.title = "Applications"
    ws.append(["#","Date Added","Company","Role","Job Link","Location / Remote","Salary / Range","Source","Status",
               "Date Applied","Follow-up Date","Contact / Recruiter","Resume Used","Notes","Apply Link"])
    for c, w in zip("ABCDEFGHIJKLMNO", [5,12,22,30,45,20,18,14,14,13,14,22,18,40,45]): ws.column_dimensions[c].width = w
    ws.freeze_panes = "A2"; wb.save(XLSX)
app = Flask(__name__, static_folder="static", static_url_path="/static")

def iso(v): return v.date().isoformat() if hasattr(v, "date") else (v.isoformat() if isinstance(v, date) else (v or ""))
def parse(v):
    try: return date.fromisoformat(v) if v else None
    except ValueError: return None

def read_rows():
    ws = load_workbook(XLSX)["Applications"]
    rows = []
    for r in ws.iter_rows(min_row=2, values_only=True):
        if not any(r): continue
        d = dict(zip(COLS, r))
        for k in ("added","applied","followup"): d[k] = iso(d[k])
        rows.append({k: ("" if v is None else v) for k, v in d.items()})
    return rows

def save(mutator):
    with lock:
        wb = load_workbook(XLSX); ws = wb["Applications"]
        res = mutator(ws)
        try: wb.save(XLSX)
        except PermissionError: raise RuntimeError("Close the Excel file first - it is open and locked.")
        return res

@app.get("/")
def home(): return send_from_directory("static", "index.html")

@app.get("/api/export")
def export():
    """Download a copy of the Excel file (read under the lock so it is never half-written)."""
    with lock, open(XLSX, "rb") as f: data = f.read()
    name = f"job-applications-{date.today().isoformat()}.xlsx"
    return send_file(io.BytesIO(data), as_attachment=True, download_name=name,
                     mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

@app.get("/api/jobs")
def jobs():
    rows = read_rows(); today = date.today()
    counts = {s: sum(1 for r in rows if r["status"] == s) for s in STATUSES}
    applied_like = sum(counts[s] for s in ("Applied","Screening","Interview","Offer","Rejected","No Response"))
    due = [r for r in rows if r["status"] in ("To Apply","Applied") and parse(r["followup"]) and parse(r["followup"]) <= today]
    return jsonify(rows=rows, statuses=STATUSES, counts=counts, total=len(rows),
                   applied_week=sum(1 for r in rows if parse(r["applied"]) and parse(r["applied"]) >= today - timedelta(days=7)),
                   interview_rate=round(100*(counts["Interview"]+counts["Offer"])/applied_like) if applied_like else 0,
                   due=[r["id"] for r in due], excel=XLSX)

@app.post("/api/jobs")
def add():
    body = request.get_json(force=True)
    if body.get("manual"):
        g = lambda k: (body.get(k) or "").strip()
        if not (g("company") or g("role")): return jsonify(error="Enter at least a company or a role."), 400
        url = g("url")
        if url and any(r["url"] == url for r in read_rows()): return jsonify(error="This link is already in your list."), 409
        followup = date.today() + timedelta(days=7)
        def add_manual(ws):
            n = ws.max_row
            ws.append([n, date.today(), g("company"), g("role"), url, g("location"), g("salary"), "Manual entry",
                       "To Apply", None, followup, g("contact"), None, g("notes"), g("apply")])
            for c in (2, 10, 11): ws.cell(ws.max_row, c).number_format = "dd-mmm-yyyy"
            return n
        try: n = save(add_manual)
        except RuntimeError as e: return jsonify(error=str(e)), 423
        return jsonify(ok=True, id=n, extracted={"company": g("company"), "role": g("role")})
    url = (body.get("url") or "").strip(); pasted = (body.get("text") or "").strip() or None
    if not url.startswith("http"): return jsonify(error="Paste a full link starting with http"), 400
    if any(r["url"] == url for r in read_rows()): return jsonify(error="This link is already in your list."), 409
    try:
        data = extract.extract(url, pasted)
    except requests.HTTPError as e:
        code = e.response.status_code if e.response is not None else 0
        return jsonify(error=f"The site blocked automatic reading (HTTP {code}). Paste the post text below and try again.", needs_text=True), 422
    except Exception as e:
        return jsonify(error=f"Could not read the page ({type(e).__name__}). Paste the post text below.", needs_text=True), 422
    followup = date.today() + timedelta(days=7)
    def add_row(ws):
        n = ws.max_row
        ws.append([n, date.today(), data["company"], data["role"], url, data["location"], data["salary"],
                   "Pasted link", "To Apply", None, followup, data["contact"], None, data["notes"], data["apply_link"]])
        for c in (2, 10, 11): ws.cell(ws.max_row, c).number_format = "dd-mmm-yyyy"
        return n
    try: n = save(add_row)
    except RuntimeError as e: return jsonify(error=str(e)), 423
    return jsonify(ok=True, id=n, extracted=data)

@app.patch("/api/jobs/<int:jid>")
def update(jid):
    body = request.get_json(force=True)
    field_col = {"status": 9, "company": 3, "role": 4, "location": 6, "salary": 7, "applied": 10, "followup": 11, "contact": 12, "resume": 13, "notes": 14, "apply": 15}
    def mut(ws):
        for row in range(2, ws.max_row + 1):
            if ws.cell(row, 1).value == jid:
                for k, v in body.items():
                    if k not in field_col: continue
                    if k in ("applied", "followup"): v = parse(v)
                    ws.cell(row, field_col[k], v or None)
                    if k in ("applied", "followup"): ws.cell(row, field_col[k]).number_format = "dd-mmm-yyyy"
                if body.get("status") == "Applied" and not ws.cell(row, 10).value:
                    ws.cell(row, 10, date.today()).number_format = "dd-mmm-yyyy"
                    ws.cell(row, 11, date.today() + timedelta(days=7)).number_format = "dd-mmm-yyyy"
                return True
        return False
    try: ok = save(mut)
    except RuntimeError as e: return jsonify(error=str(e)), 423
    return (jsonify(ok=True) if ok else (jsonify(error="not found"), 404))

if __name__ == "__main__":
    ensure_workbook()
    print("Excel file:", XLSX); app.run(port=5055, debug=False)
