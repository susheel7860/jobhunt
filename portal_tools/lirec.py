"""Record LinkedIn Easy Apply results in the tracker. Needs $S/li_res.json (from libatch.py) and optional
$S/li_scores.json {"<linkedin job id>": score}. EXPECTED_LPA and EXPECTED_HOW in the environment set the salary note."""
import json, subprocess, re, pathlib, os, sys
sys.path.insert(0, "."); import jobagent
PREFIX = jobagent.file_prefix()
S = os.environ.get("S", "scratch").rstrip("/") + "/"
R=json.load(open(S+"li_res.json")); done=json.load(open(S+"li_done.json")) if pathlib.Path(S+"li_done.json").exists() else {}
HI=json.load(open(S+"li_scores.json")) if pathlib.Path(S+"li_scores.json").exists() else {}
LPA=os.environ.get("EXPECTED_LPA","20"); HOW=os.environ.get("EXPECTED_HOW","no band in posting; market estimate")
JA=[".venv/bin/python","jobagent.py"]
for jid,r in R.items():
    if jid in done or r["result"]!="applied": continue
    parts=[x.strip() for x in r["card"].split("|")]; title=parts[0]; company=parts[2] if len(parts)>2 else "?"; loc=parts[3] if len(parts)>3 else "India"
    jdf=pathlib.Path("apps/_inbox")/f"linkedin-{jid}.txt"; jdf.write_text(re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]","",r.get("jd") or "see link"))
    url=f"https://www.linkedin.com/jobs/view/{jid}/"
    out=subprocess.run(JA+["add",url,"--company",company,"--title",title,"--location",loc,"--source","portal","--jd-file",str(jdf)],capture_output=True,text=True)
    m=re.search(r"([a-z0-9-]+-[0-9a-f]{6})", out.stdout+out.stderr)
    if not m: print("ADD FAIL", jid, out.stdout[-80:], out.stderr[-80:]); continue
    tid=m.group(1); sc=HI.get(jid,72); fam=r.get("family") or "llm"
    pdf=f"apps/_family/{fam}/{PREFIX}_Resume_{fam.upper()}.pdf"
    subprocess.run(JA+["set",tid,f"score={sc}","status=applied",f"reason=LinkedIn Easy Apply match: {title} at {company}, {loc}",f"confirmation=LinkedIn Easy Apply: application sent; answers: {' ; '.join(r.get('log',[]))[:300]}"],capture_output=True)
    subprocess.run([".venv/bin/python","portal_tools/light.py",tid,LPA,HOW],capture_output=True)
    subprocess.run(JA+["set",tid,f"resume_pdf={pdf}"],capture_output=True)
    pk=subprocess.run(JA+["package",tid],capture_output=True,text=True); done[jid]=tid; print(tid, "|", fam, "|", pk.stdout.strip().split("/")[-1][:60])
    json.dump(done, open(S+"li_done.json","w"), indent=1)
