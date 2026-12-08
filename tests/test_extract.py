import extract

def test_apply_links_ignore_linkedin_and_portfolios():
    t = "Apply: https://jobs.lever.co/acme/1 me: https://www.linkedin.com/in/x site https://me.vercel.app"
    assert extract.find_apply_links(t) == ["https://jobs.lever.co/acme/1"]

def test_linkedin_redirect_is_unwrapped():
    t = "https://www.linkedin.com/redir/redirect?url=https%3A%2F%2Fboards.greenhouse.io%2Fx%2Fjobs%2F9&h=1"
    assert extract.find_apply_links(t) == ["https://boards.greenhouse.io/x/jobs/9"]

def test_salary_patterns():
    assert extract.SALARY.search("Up to $4,000 USD/month").group(0).startswith("Up to $4,000")
    assert extract.SALARY.search("years 5 months") is None
    assert extract.SALARY.search("45-47 LPA")

def test_pasted_text_fields():
    d = extract.extract("https://example.com/j", "Hiring: Backend Engineer\nCompany: Acme\nLocation: Remote\nApply: jobs@acme.io")
    assert d["role"] == "Backend Engineer" and d["company"] == "Acme"
    assert d["contact"] == "jobs@acme.io" and d["location"] == "Remote"
