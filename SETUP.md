# QuizMaster — Localhost & Cloud Deployment Guide

## 1. Run Locally (Zero Config)
QuizMaster automatically creates and seeds `quizmaster.db` (SQLite) when MySQL is not configured, with 3 subjects, 3 sample quizzes (up to 10 minutes), and demo accounts:
- **Student**: `student@quizmaster.local` / `Student@1234` (Deboshmita Dutta Momo)
- **Admin**: `admin@quizmaster.local` / `Admin@1234`

```bash
pip install -r requirements.txt
python app.py
```
Open `http://127.0.0.1:5000`.

---

## 2. Deploy Free Online on Render (Recommended)
1. Push this project folder to a GitHub repository.
2. Go to [render.com](https://render.com) → **New +** → **Blueprint** (or **Web Service**) and connect your GitHub repo.
3. Render automatically reads `render.yaml` (`buildCommand`, `gunicorn` `startCommand`, `/health` check, `SECRET_KEY`, and `DB_BACKEND=sqlite`).
4. Click **Deploy** — in ~2 minutes you get a permanent public `https://quizmaster-xxxx.onrender.com` URL that works on both PC and phone.

> Note: On Render's free tier, SQLite resets if the instance spins down or redeploys. For permanent data storage in production, connect a cloud MySQL database (e.g. Aiven, Railway, or TiDB Cloud), run `schema.sql`, and set `DB_BACKEND=mysql`, `DB_HOST`, `DB_USER`, `DB_PASSWORD`, `DB_NAME`, and `DB_PORT` in Render Environment Variables.

---

## 3. Deploy on PythonAnywhere or Replit
- **Replit:** Import the repo/folder, install `requirements.txt`, and run `python app.py`.
- **PythonAnywhere:** Upload the files, install requirements in a virtualenv, and point your WSGI file to `from app import app as application`.
