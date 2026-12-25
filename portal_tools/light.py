"""Light tailoring for portal quick-applies: short cover note + answers.md + the general resume.

Usage (from the project folder): portal_tools/light.py <job id> <expected figure> "<how you got it>"
The note comes from data/quick_note.md (copy data/quick_note.example.md); {company} and {title}
are filled in. Facts come from config.toml [profile] and data/answers.toml."""
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "portal_tools")]
import answers  # noqa: E402
import jobagent  # noqa: E402

jid, expected, how = sys.argv[1], sys.argv[2], sys.argv[3]
cfg = jobagent.load_cfg()["profile"]
J = json.loads((ROOT / "data" / "jobs.json").read_text())[jid]
d = ROOT / "apps" / jid
d.mkdir(parents=True, exist_ok=True)
co, title = J["company"], J["title"]
general = f"apps/_general/{jobagent.file_prefix()}_Resume.pdf"
unit = answers.UNIT

tpl = ROOT / "data" / "quick_note.md"
if not tpl.exists():
    sys.exit("data/quick_note.md missing: copy data/quick_note.example.md and write your own note")
cover = tpl.read_text().format(company=co, title=title, name=cfg["name"], email=cfg["email"], phone=cfg.get("phone", ""))

F = answers.F
answers_md = f"""# Form answers: {co} / {title}

- Expected CTC: {expected} {unit} ({how})
- Current CTC: {cfg.get("current_ctc") or (str(F.get("current_ctc", "")) + " " + unit)}
- Notice period: {cfg.get("notice_period") or str(F.get("notice_days", "")) + " days"}
- Open to relocation: {cfg.get("willing_to_relocate", "")}
- Current location: {cfg.get("location", "")}
- Years of experience: {cfg.get("years_experience", F.get("total_years", ""))}
- Resume sent: the profile resume on the portal ({general})
"""
(d / "cover.md").write_text(cover)
(d / "answers.md").write_text(answers_md)
subprocess.run([sys.executable, str(ROOT / "jobagent.py"), "set", jid, f"resume_pdf={general}"], capture_output=True)
print("light-tailored", jid)
