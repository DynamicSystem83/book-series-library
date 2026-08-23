# Book Series Library

A Render-ready web app for tracking book series. The backend is Flask with a PostgreSQL database, and the frontend is React.

## Features

- Add API-backed series from a title search using the Google Books Volumes API.
- Add manual series when the API cannot find useful results.
- Track user rating, owned books, and read books.
- Expand API-backed entries to edit per-book owned/read status.
- Refresh all API-backed entries to pull an updated book list.
- Export the database to XML and import XML back into the database.

## Local development

Backend:

```bash
cd backend
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
flask --app app run --debug
```

Frontend:

```bash
cd frontend
npm install
npm run dev
```

The backend falls back to SQLite when `DATABASE_URL` is not set. Render will inject PostgreSQL through `render.yaml`.

## Deploy on Render

1. Push this folder to a Git repository.
2. In Render, create a new Blueprint from the repository.
3. Render will create a Docker Web Service and PostgreSQL database from `render.yaml`.

The Flask app serves `frontend/dist` in production, so one Render Web Service hosts both the API and React app.
