# Job Tracker

A free, local to-do list for job applications. Paste a job link and it pulls out the company, role, location, salary, apply email and **apply link**, saves them to an Excel file, and shows a dashboard with an "Apply now" queue so you stop forgetting links saved in Notepad or WhatsApp.

- **No API keys, no AI, no cost.** Extraction is plain parsing: JSON-LD `JobPosting` data, page meta tags, and regex.
- **Your data stays on your machine** in a normal `.xlsx` file you can open in Excel.
- **Two ways to add a job:** paste a link, or enter the fields manually.
- **Dashboard:** counts per status, applied this week, interview rate, follow-ups due, editable status and apply link.

## Run it

```bash
pip install -r requirements.txt
python app.py
```

Open http://localhost:5055. On first run it creates `job-applications-tracker.xlsx` next to `app.py`. Set `JOB_XLSX` to use a file elsewhere. Close the file in Excel before saving from the page, or Excel's lock blocks the write.

## How extraction works

1. Fetch the page with `requests` (follows redirects, so `lnkd.in` short links work).
2. Use the page's structured `JobPosting` JSON-LD if present.
3. Otherwise read `og:` meta tags and the post text. Normalise fancy Unicode, then match `Position:` / `Company:` / `Location:` lines, "hiring" titles, salary patterns, emails and external apply links.
4. If a site blocks automatic reading (LinkedIn rate-limits), paste the post text and the same rules run on it.

Extraction is rule-based, so it can miss or mislabel details, company names most of all. Check the saved row and edit it.

## API

| Call | Purpose |
|---|---|
| `GET /api/jobs` | rows plus dashboard numbers |
| `POST /api/jobs` | add from `{url, text?}` or manually with `{manual: true, company, role, ...}` |
| `PATCH /api/jobs/<id>` | update status or any field |

Statuses: To Apply, Applied, Screening, Interview, Offer, Rejected, Withdrawn, No Response.

## Roadmap

- Browser extension to send the page you are already logged into (avoids login walls and rate limits)
- Reminder notifications for due follow-ups

MIT licensed.
