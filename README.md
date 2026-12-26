# Life OS

A personal goals, routine and reflection system. Plain files in git, a small Python CLI,
a one-tap phone app, and scheduled Claude runs that sync the watch and food log, send a
morning brief and evening check-in, and do the Saturday review.

## What's where
```
config/profile.yaml       targets: wake/bed, nutrition (nutritionist plan), values, review times
config/habits.yaml        5 core daily habits + focus-habit pool (2 rotate in each week)
config/week_template.yaml default week (training, work location) Sunday to Saturday
goals/2027.yaml           vision → goals → quarterly + monthly milestones (DRAFT)
data/logs/YYYY-MM-DD.json one file per day: sleep, activities, diet, habits, reflections
data/weeks/<sunday>.yaml  auto-generated weekly plan (+ Claude's coach notes)
data/books.yaml           books: status, format, your key notes
data/inbox/               connector pulls waiting to be ingested
reviews/<sunday>.md       weekly reviews
journal/journal-log.md    running journal in English (chat + app notes), copied weekly to Google Drive
CLAUDE.md                 coaching playbook every Claude session follows
```

## How the week runs
- **Every morning 05:45** Claude pulls last night's COROS sleep and yesterday's Strava + Fuel & Body,
  and emails a brief: today's training, wake target, focus-habit progress, a value and a book note.
- **During the day** tap meditation, reading and focus habits in the app, or tell Claude in chat
  ("read 20, meditated 10").
- **Every evening 20:30** a check-in: what's done, what a 2-minute version could still save, prep
  for tomorrow, and the reflection prompts.
- **Saturday 19:00** weekly review + next week's plan. Monthly and quarterly reviews on the last
  Saturday of the month / quarter.

## Smart rules
- **Wake target ladder:** starts at 06:00 and moves 15 min earlier only after a week with 5+
  on-target wakes, down to 05:00.
- **Focus rotation:** the 2 focus habits are the weakest over the last 2 weeks (ties broken by
  priority). A habit rotates out by itself once it's consistently done.
- **Never miss twice:** reviews flag any core habit missed two days running.

## CLI
```
pip install -e .            # or: pip install -r requirements.txt
lifeos tick reading --min 20
lifeos tick room
lifeos rest
lifeos reflect morning --feel "calm" --top3 "budget;swim;CMA 30" --next "pack bag"
lifeos today
lifeos plan --week 2026-12-20 --save
lifeos review --week 2026-12-13
lifeos brief morning
lifeos book note "Man's Search for Meaning" --text "..."
```

## Phone app
`streamlit run app/streamlit_app.py` runs it on your computer. For your phone, deploy free on
[Streamlit Community Cloud](https://share.streamlit.io): New app → this repo → `app/streamlit_app.py`,
then add secrets:
```
LIFEOS_GIT_PUSH = "1"
LIFEOS_REPO = "<your-github-user>/life-os"
GITHUB_TOKEN = "<fine-grained token with Contents: read/write on this repo only>"
```
Every tap is then committed to the repo, where Claude picks it up. Add the page to your home screen.

## Tests
`python -m pytest -q`
