# Blackboard Submissions Downloader

Auto-download all student submissions from a Blackboard "Needs Grading" queue, naming files by student name and organizing by assignment. Built for instructors/TAs at schools running Blackboard Learn (Original UI, including the version embedded inside Blackboard Ultra courses).

## What it does

- Walks the entire **Needs Grading** queue using the right-arrow ("Grade Next Item") button
- For each submission, downloads all attachments to `~/Desktop/{Assignment Name}/`
- Names files `{Student Name}.{ext}`; multiple files become `_1`, `_2`, etc.
- Auto-detects when the queue moves to a new assignment and creates a new folder
- Skips students with multiple attempts where the latest isn't currently shown (logged for manual review)
- Resumable: just re-launch and navigate to where you left off

## Why

Blackboard Learn Original used to have a "Download All Submissions" zip; Ultra removed it. With 100+ students × multiple assignments, manually clicking through the grader UI is unreasonable. This script reuses your existing browser login (no SSO/MFA scripting needed).

## Requirements

- macOS / Linux / Windows
- Python 3.9+
- A Blackboard course you have grading access to

## Setup

```bash
git clone https://github.com/<you>/Elearning-downloader.git
cd Elearning-downloader
python3 -m venv .venv
source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install playwright
python -m playwright install chromium
```

Open `download.py` and change `START_URL` to your school's eLearning URL (e.g. `https://elearning.your-school.edu/`).

## Usage

```bash
python download.py
```

1. A Chromium window opens. Sign in to your eLearning (SSO/MFA as usual). Login persists in `browser_data/` so you only do this once.
2. Navigate to the **Needs Grading** view, then open **the first student's grading page** (you should see the student's name, their submission, and a `>` arrow on the right).
3. Return to terminal, press Enter. The script processes the current student then auto-clicks `>` to move on.
4. When the queue advances into a new assignment, a new `~/Desktop/{Assignment Name}/` folder is created automatically.

### Test mode first

Edit `download.py`:

```python
MAX_STUDENTS = 3   # try 3 students first, then set back to None
```

### If something hangs

The script handles most cases (auto-dismissing modals, retrying frame lookups). If wait-for-next times out, it asks you to manually click `>` and press Enter to continue — no progress lost.

## Output

```
~/Desktop/
  A04 ATM Deposit Design Model/
    Aidan Smith.pdf
    Maria Garcia_1.pdf
    Maria Garcia_2.zip
    Team 7.pdf
  Lab 5 Final Project/
    ...

Elearning-downloader/
  downloaded.txt   # success log (assignment, name, files)
  skipped.txt      # students needing manual review
```

## Skipped cases

Logged to `skipped.txt` for manual handling:
- **Multiple attempts where the displayed one isn't the latest** (`Attempt 1 of 3`) — the script doesn't try to switch attempts to avoid clicking the wrong thing
- **No attachments** (student didn't submit, or submitted text-only)
- **Download failed** (network/auth issue)

## Files

- `download.py` — main script
- `probe.py` — DOM discovery helper (run once on a grading page to dump frame structure if your school's theming is different)
- `diag.py` — diagnostic: prints all tabs/frames URLs, useful when `download.py` can't find the grading frame

## Privacy

`.gitignore` excludes:
- `browser_data/` — your auth session (NEVER commit this)
- `downloaded.txt` / `skipped.txt` — student names (FERPA)
- `probe_report.json` / `probe_screenshot.png` — DOM dumps that contain student data

Don't disable these.

## Caveats

- Built and tested against UT Dallas eLearning (Blackboard Learn Original embedded in Ultra). Other schools' theming may shift selectors slightly — if so, run `diag.py` and `probe.py` and adjust.
- Group assignments show "Team N" instead of a person's name; the script uses the team label as the filename.
- The script doesn't enter grades or feedback — download only.

## License

MIT
