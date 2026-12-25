"""Honest answers for job-site screening questions (Naukri chatbot, LinkedIn Easy Apply, short forms).

Every fact comes from data/answers.toml (copy data/answers.example.toml). The rules are deliberately
strict: a question gets an automatic answer only when the file supports it; anything else returns
None, and the caller stops on that job and leaves it for you. A wrong "Yes" sent to a recruiter
is worse than a skipped application.

    from answers import yn, answer_q, set_expected
    set_expected("25 LPA")          # per job, from the JD band or market rate
    answer_q("What is your current CTC?")   -> "12 LPA"
    yn("Do you have 6+ years of experience in Data Science?")  -> "No"
"""
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_A = tomllib.loads((ROOT / "data" / "answers.toml").read_text()) if (ROOT / "data" / "answers.toml").exists() else {}
F = _A.get("facts", {})
SK = _A.get("skills", {})


def _word(pat):
    """Whole words only (plurals allowed): "rag" must not match "Ragas", but "LLM" matches "LLMs"."""
    return rf"(?<![a-z0-9])(?:{pat})(?:s|es)?(?![a-z0-9])" if pat else ""


SKILL_YEARS = [(re.compile(_word(p), re.I), float(y)) for p, y in SK.get("skill_years", [])]
TEXT_RULES = [(re.compile(r["match"], re.I), r["answer"]) for r in _A.get("text", [])]
HAVE = _word(SK.get("have", ""))
LACK = _word(SK.get("lack", ""))
UNSURE = _word(SK.get("unsure", ""))
TOTAL = float(F.get("total_years", 0))
MAX_YES = float(F.get("max_years_yes", TOTAL))
UNIT = F.get("ctc_unit", "LPA")
EXPECTED = F.get("default_expected", "")


def set_expected(value):
    global EXPECTED
    EXPECTED = value


def _num(x):
    return str(int(x)) if float(x).is_integer() else str(x)


def _has(pat, q):
    return bool(pat) and bool(re.search(pat, q, re.I))


def unsure(q):
    """Tools named in the question that you only partly know: never auto-answer those."""
    return sorted({m.group(0) for m in re.finditer(UNSURE, q, re.I)}) if UNSURE else []


def years_for(q):
    """Most conservative years figure among every skill the question names; None if none known."""
    if _has(LACK, q):
        return 0
    hits = [y for pat, y in SKILL_YEARS if pat.search(q)]
    return min(hits) if hits else None


def yn(q):
    """Yes/No questions. Returns "Yes", "No" or None (= leave it for the person)."""
    ql = q.lower()
    if re.search(r"b\.?\s?tech|b\.?\s?e\.|bachelor", ql) and re.search(r"degree|hold|have|completed", ql):
        return "Yes" if F.get("bachelor_degree") else "No"
    if re.search(r"\bpg\b|ph\.?d|post.?graduat|master'?s|m\.?tech|mba\b", ql):
        return "Yes" if F.get("masters_degree") else "No"
    if re.search(r"relocat", ql):
        return "Yes" if F.get("willing_to_relocate") else "No"
    if unsure(ql) and re.search(r"have you|do you have|worked|experience|hands.?on|familiar", ql):
        return None
    if _has(LACK, ql):
        return "No"
    if re.search(r"serving (your )?notice|on notice|immediate joiner|join (immediately|within (7|15|30) days)", ql):
        return "Yes" if int(F.get("notice_days", 60)) <= 30 or F.get("serving_notice") else "No"
    if re.search(r"currently (employed|working)", ql):
        return "Yes" if F.get("currently_employed", True) else "No"
    if re.search(r"authori[sz]ed|legally|eligible to work|work permit|right to work|citizen", ql):
        where = F.get("work_authorized_in", "").lower()
        return "Yes" if where and where in ql else ("No" if where else None)
    if re.search(r"sponsor", ql):
        return "Yes" if F.get("needs_sponsorship_abroad") else "No"
    m = re.search(r"(?:minimum|at least|min\.?)\s*(?:of\s*)?(\d+)\s*\+?\s*(?:years|yrs)|(\d+)\s*\+\s*(?:years|yrs)", ql)
    if m:  # "N+ years of X": compare with what you really have, never round up
        n = int(m.group(1) or m.group(2))
        if n > MAX_YES:
            return "No"
        y = years_for(ql)
        if y is not None:
            return "Yes" if y >= n else "No"
        if re.search(r"total|overall|professional|industry|work experience", ql):
            return "Yes" if TOTAL >= n else "No"
        return None
    if re.search(r"comfortable|willing|open to|available|agree|able to|can you|commut|interested", ql):
        return "Yes" if F.get("flexible", True) else None
    if re.search(r"do you have|have you|hands.?on|worked|experience|built|deployed|familiar|proficien", ql) and _has(HAVE, ql):
        return "Yes"
    return None


def answer_q(q):
    """Any question (free text, number or option). Returns the answer text or None."""
    ql = q.lower()
    for pat, ans in TEXT_RULES:  # your own free-text answers win
        if pat.search(ql):
            return ans
    if unsure(ql) and re.search(r"how many years|years of experience|experience do you have", ql):
        return "0"
    if unsure(ql) and re.search(r"have you|do you have|worked with|experience with|hands.?on", ql):
        return None
    if re.search(r"current.{0,15}(ctc|salary|compensation|annual)", ql):
        if re.search(r"monthly|per month", ql) and F.get("current_monthly"):
            return _num(F["current_monthly"])
        return f"{_num(F['current_ctc'])} {UNIT}" if "current_ctc" in F else None
    if re.search(r"expected ctc|expected salary|expected annual|salary expectation|expected compensation", ql):
        return EXPECTED or None
    if re.search(r"notice", ql) and re.search(r"weeks", ql):
        return _num(round(int(F.get("notice_days", 60)) / 7))
    if re.search(r"notice|days to join|joining time|how soon|(how many|within|number of) days", ql):
        return _num(F.get("notice_days", 60)) if "days" in ql else f"{_num(F.get('notice_days', 60))} days"
    if re.search(r"graduation year|year of graduation|passing year|batch", ql) and F.get("graduation_year"):
        return _num(F["graduation_year"])
    if re.search(r"current location|where are you (currently )?(based|located)|present location|current city", ql):
        return F.get("location") or None
    if re.search(r"linkedin", ql):
        return F.get("linkedin") or None
    if re.search(r"github", ql):
        return F.get("github") or None
    if re.search(r"portfolio|website", ql):
        return F.get("portfolio") or F.get("github") or None
    if re.search(r"employment type|full.?time or|job type", ql):
        return F.get("employment_type") or None
    if re.search(r"product management|people management|team lead|managing a team", ql) and re.search(r"years", ql):
        return _num(F.get("management_years", 0))
    if re.search(r"how many years|years of (work )?experience|experience do you have|\byrs\b|^years", ql):
        y = years_for(ql)
        if y is not None:
            return _num(y)
        if re.search(r"total|overall|professional|industry|it |work experience|software", ql):
            return _num(TOTAL)
        return None
    if re.search(r"(do you have|have you|hands.?on|worked (on|with)|experience (with|in|of))", ql) and not re.search(r"how many|years", ql):
        if _has(LACK, ql):
            return "No"
        if _has(HAVE, ql):
            return "Yes"
    return yn(q)


def run_chatbot(p, log):
    """Naukri's apply chatbot drawer: answer each question or stop ("stuck") on the first one we can't."""
    for _ in range(12):
        p.wait_for_timeout(1500)
        t = p.locator("body").inner_text()
        if "Applied to" in t or "Your application has been" in t or "applied successfully" in t.lower():
            return "applied"
        cb = p.locator("._chatBotContainer")
        if not cb.count():
            return "no chatbot"
        bot = p.locator("._chatBotContainer li.botItem")
        if bot.count():
            qs = [l.strip() for l in bot.nth(bot.count() - 1).inner_text().splitlines() if l.strip()]
        else:
            qs = [l.strip() for l in cb.first.inner_text().splitlines() if l.strip() and l.strip() not in ("Save", "Skip", "Submit")]
        opts = p.locator("._chatBotContainer label.ssrc__label")
        if not opts.count():
            ch = p.locator("._chatBotContainer .chatbot_Chip")
            chn = [o.inner_text().strip() for o in ch.all()] if ch.count() else []
            if chn and any(c.lower() != "skip this question" for c in chn):
                opts = ch
        names = [o.inner_text().strip() for o in opts.all()] if opts.count() else []
        qs = [x for x in qs if x not in names] or qs
        q = qs[-1] if qs else ""
        yesno = bool(names) and set(n.lower() for n in names) <= {"yes", "no", "skip this question"}
        a = yn(q) if yesno else answer_q(q)
        if a is None:
            log.append("Q? " + q[:120])
            return "stuck"
        log.append(f"Q: {q[:80]} -> {a}")
        if opts.count():
            pick = next((i for i, n in enumerate(names) if n.lower() == a.lower()), None)
            if pick is None:
                pick = next((i for i, n in enumerate(names) if n.lower().startswith(a.lower()) or a.lower() in n.lower()), None)
            if pick is None:
                log.append("opts " + str(names[:8]))
                return "stuck"
            opts.nth(pick).click()
            p.wait_for_timeout(500)
        else:
            ta = p.locator("._chatBotContainer .textArea, ._chatBotContainer [contenteditable=true], ._chatBotContainer input[type=text]").first
            ta.click()
            p.keyboard.press("Control+A")
            p.keyboard.type(a, delay=40)
            p.wait_for_timeout(400)
        sv = p.locator("._chatBotContainer .sendMsg, ._chatBotContainer button:has-text('Save'), ._chatBotContainer [class*=send]").first
        if sv.count():
            sv.click()
        else:
            p.keyboard.press("Enter")
        p.wait_for_timeout(2500)
    return "loop"
