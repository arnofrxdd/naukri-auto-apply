# Naukri Auto-Apply (AI-Powered)

Automated job application tool for **Naukri Recommended Jobs** using **Playwright (Chromium)** and **OpenAI** to automatically answer recruiter screening chatbot questions based on your `profile.txt`.

---

## Features
- **Manual Login with Persistent Session:** Opens a real Chromium browser window for you to log in manually (supports OTP/CAPTCHA), then saves your session in `browser_profile/` so you stay logged in for future runs.
- **Smart Job Filtering:** Filters recommended jobs by `INCLUDE_KEYWORDS` and `SKIP_KEYWORDS` in `naukri_apply.py`.
- **AI Screening Question Responder (`ai_responder.py`):** Uses OpenAI (`gpt-4o-mini` by default) + your `profile.txt` to answer text, radio, and checkbox screening questions automatically.
- **Parallel Workers:** Applies across multiple browser tabs concurrently (`--workers 3` by default).
- **Dry-Run Mode:** Preview matched jobs before applying.

---

## Prerequisites
- **Python 3.10+**
- **OpenAI API Key** (from [platform.openai.com/api-keys](https://platform.openai.com/api-keys))

---

## Setup Guide (Start to Finish)

### 1. Create a Virtual Environment & Install Dependencies
```bash
cd naukri-auto-apply
python3 -m venv .venv
source .venv/bin/activate        # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium
```

### 2. Add Your OpenAI API Key (`.env`)
Create a `.env` file in the project root:
```env
OPENAI_API_KEY=sk-your-openai-api-key-here
OPENAI_MODEL=gpt-4o-mini
```
*(Do not share or commit your `.env` file.)*

### 3. Fill Out Your Candidate Profile (`profile.txt`)
Open `profile.txt` and replace the details with your own:
- Name, Phone, Email, Current Location, Relocation preference
- Role, Total Experience, Current CTC, Expected CTC, Notice Period
- Education, Certifications, Summary, Skills, Experience, Projects

The AI reads `profile.txt` to answer Naukri's screening chatbot questions accurately.

### 4. Customize Job Title Filters (Optional)
In `naukri_apply.py`, you can edit:
- `INCLUDE_KEYWORDS` — job title keywords to match (e.g. `ai`, `ml`, `python`, `backend`, `software`, `developer`)
- `SKIP_KEYWORDS` — job title keywords to ignore (e.g. `bpo`, `sales`, `support`, `qa`)

---

## How to Run

### Preview Matching Jobs First (Dry Run)
```bash
python naukri_apply.py --dry-run
```

### Run Auto-Apply
```bash
python naukri_apply.py --max 25 --workers 3
```

### First-Time Manual Login Flow
1. A **Chromium** browser window will open automatically and navigate to Naukri Recommended Jobs.
2. If you are not logged in, **log in manually** in that browser window (enter email/phone, password, OTP, etc.).
3. Once logged in, go back to your terminal and **press `Enter`**.
4. The script will scan your Recommended Jobs tabs (`Applies`, `Handpicked for you`, `Profile`, `Preferences`, `You might like`) and start applying.
5. Your login session is saved in `browser_profile/`, so you won't need to log in again on subsequent runs.

---

## CLI Options
| Flag | Default | Description |
|---|---|---|
| `--max` | `25` | Maximum number of jobs to apply to in one run |
| `--workers` | `3` | Number of parallel browser tabs |
| `--dry-run` | `false` | List matching jobs without applying |

---

## Project Files
- `naukri_apply.py` — Main Naukri recommended jobs scraper & parallel apply worker.
- `ai_responder.py` — OpenAI-powered screening question answerer.
- `profile.txt` — Your personal resume/details used by the AI.
- `.env` — Stores `OPENAI_API_KEY` and `OPENAI_MODEL`.
- `requirements.txt` — Python dependencies (`playwright`, `openai`, `python-dotenv`).
- `indeed_apply.py` — Companion auto-apply script for Indeed.
