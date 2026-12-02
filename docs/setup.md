# Setup guide

Run commands in PowerShell from `C:\PrepPath`.

## 1. Python 3.13

```powershell
winget install --id Python.Python.3.13 -e
```

Close and reopen the terminal, then check that this prints 3.13:

```powershell
py -3.13 --version
```

## 2. Virtual environment

A virtual environment keeps this project's libraries separate from the rest of the laptop.

```powershell
py -3.13 -m venv .venv
```

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements-ingest.txt -r requirements-dev.txt
```

The ingestion tools include large machine learning libraries, so expect a long download.

## 3. Test and run

```powershell
.\.venv\Scripts\python.exe -m pytest
```

```powershell
.\.venv\Scripts\python.exe -m streamlit run streamlit_app.py
```

## 4. Local settings

```powershell
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
```

## 5. Google Drive access (needed for Phase 1)

Use the Google account that can open the course folders.

1. Open the [Google Cloud console](https://console.cloud.google.com/) and create a project named `PrepPath`. Do not add billing.
2. [Enable the Google Drive API](https://console.cloud.google.com/flows/enableapi?apiid=drive.googleapis.com) for that project.
3. Go to **Menu > Google Auth platform > Branding**. Click **Get Started** and enter the app name and your support email.
4. Under **Audience**, choose **External** (Internal is only for apps inside your own Google Workspace organisation). Enter your contact email, accept the policy and click **Create**.
5. Leave the publishing status as **Testing** and add your own email as a test user (under **Audience > Test users**; this step was not on the quickstart page checked, so the menu may differ).
6. Go to **Google Auth platform > Clients > Create Client**. Choose **Desktop app** and name it.
7. Download the JSON file and save it as `secrets\google_oauth_client.json`. Create the `secrets` folder if needed. Never share or commit this file.

In Testing status the sign-in expires every 7 days, so you will sign in again when that happens.

Source: [Drive API Python quickstart](https://developers.google.com/workspace/drive/api/quickstart/python).

## 6. Later services

Do not set these up yet. Their steps are added here after checking the current documentation in that phase.

| Service | Needed in | `.env` values |
|---|---|---|
| Qdrant Cloud | Phase 2 | `QDRANT_URL`, `QDRANT_API_KEY` |
| Gemini API | Phase 3 | `GEMINI_API_KEY` |
| Supabase and an email (SMTP) provider | Phase 4 | `SUPABASE_URL`, `SUPABASE_PUBLISHABLE_KEY` |

## 7. Git identity (before your first commit)

```powershell
git config --global user.name
```

```powershell
git config --global user.email
```

Both must be yours. Set a missing name with `git config --global user.name "Your Name"`. In GitHub, open **Settings > Emails** and confirm that the same email is listed and verified on your account.
