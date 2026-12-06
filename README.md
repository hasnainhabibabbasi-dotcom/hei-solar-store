# HEI — HORIZONE ENGINEERING INNOVATION

Simple Solar E-Commerce, Services (Chatbot & Live Chat), and 10-Module Admin Panel built for Final Year Project (FYP).

## Tech Stack
- **Frontend:** Pure HTML5, **Internal CSS (`<style>`)**, Pure JavaScript (fully commented)
- **Backend:** Python **FastAPI** REST API (`backend/main.py`)
- **Database:** **Supabase** PostgreSQL (`backend/schema.sql`) with automatic Local SQLite fallback for offline testing

## Company Details
- **Company:** HEI — HORIZONE ENGINEERING INNOVATION
- **Support:** Built-in Live Chat & Customer Support Portal
- **Email:** `horizonengineeringinovation@gmail.com`
- **Head Office:** Midway Centerum, 1st Floor, Office M-20, Murree Road, Rawalpindi
- **Site Office:** Main Samli Dam Road, Bhara Kahu, Islamabad

## Run Locally (1 Command)
```powershell
cd backend
python -m uvicorn main:app --reload
```
Then open `http://127.0.0.1:8000` in your browser!

## Default Admin Login
- **Email:** `admin@hei.pk`
- **Password:** `Admin@123`

## Deployment (100% Free)
1. **Database:** Run `backend/schema.sql` in Supabase SQL Editor.
2. **Backend:** Deploy `backend/` on **Render.com** (connect GitHub repo using `render.yaml`) and set `SUPABASE_URL` & `SUPABASE_SERVICE_ROLE_KEY`.
3. **Frontend:** Update `LIVE_BACKEND_URL` in `frontend/config.js` with your Render URL and enable **GitHub Pages**.
