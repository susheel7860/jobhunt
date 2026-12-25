#!/usr/bin/env bash
# Sets up jobhunt in this folder and installs the /jobhunt skill for Claude Code.
set -euo pipefail
HOME_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$HOME_DIR"

command -v google-chrome >/dev/null || echo "WARN: google-chrome not found (needed for the agent window and PDFs)"
command -v pdfinfo >/dev/null || echo "WARN: pdfinfo not found (sudo apt install poppler-utils / brew install poppler)"

[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt

# your private files, from the examples (never overwritten, all git-ignored)
[ -f config.toml ] || cp config.example.toml config.toml
[ -f resume.html ] || cp resume.example.html resume.html
for f in answers.toml writing_style.md quick_note.md profile_pack.md; do
  ex="data/${f%.*}.example.${f##*.}"
  [ -f "data/$f" ] || cp "$ex" "data/$f"
done
[ -f data/jobs.json ] || echo '{}' > data/jobs.json
mkdir -p apps/_inbox apps/_general applications

# the skill, with this folder's path filled in
mkdir -p ~/.claude/skills/jobhunt
sed "s#{{JOBHUNT_HOME}}#$HOME_DIR#g" skill/SKILL.md > ~/.claude/skills/jobhunt/SKILL.md

cat <<MSG

Installed. Skill: ~/.claude/skills/jobhunt/SKILL.md

Before the first run, make these yours (all stay on your machine, git-ignored):
  config.toml             your details, search, salary floor, auto_submit (start with false)
  resume.html             your one-page resume (the only source of facts)
  data/answers.toml       honest answers to screening questions
  data/writing_style.md   how your writing sounds, with samples
  data/quick_note.md      the short note sent with job-site applications
  data/profile_pack.md    what goes on your job-site profiles

Then in Claude Code, from any folder:  /jobhunt find   (or /jobhunt for a full run)
Tracker portal:  .venv/bin/streamlit run portal.py   ->  http://127.0.0.1:8501
MSG
