import json, re
import os
S = os.environ.get("S", "scratch").rstrip("/") + "/"  # your working folder (lane scratch dir)
os.makedirs(S, exist_ok=True)
JS="""()=>[...document.querySelectorAll('a#employer-profile-opportunity')].map(a=>{try{const o=angular.element(a).scope().opp; return {id:o.id, job_id:o.job.id, title:o.job.title, company:o.employer.company_name, hiring:o.job.hiring_company_name, locations:o.job.locations, keywords:o.job.keywords, url:'https://www.instahyre.com'+o.job.opportunity_url, strong:o.is_strong_match, score:o.score, tagline:o.employer.company_tagline, size:o.employer.employee_count}}catch(e){return {err:String(e)}}})"""
p.goto("https://www.instahyre.com/candidate/opportunities/?matching=true", wait_until="domcontentloaded", timeout=40000); p.wait_for_timeout(5000)
allj=[]
for page in range(1,8):
    cards=p.evaluate(JS); allj+=cards; print("page", page, len(cards))
    nxt=[e for e in p.get_by_text("Next »", exact=False).all() if e.is_visible()]
    if not nxt: break
    nxt[-1].scroll_into_view_if_needed(); nxt[-1].click(); p.wait_for_timeout(4500)
    if len(allj)>=139: break
seen=set(); uniq=[c for c in allj if c.get("id") and not (c["id"] in seen or seen.add(c["id"]))]
json.dump(uniq, open(S+"ih_list.json","w"), indent=1); print("total", len(uniq))
