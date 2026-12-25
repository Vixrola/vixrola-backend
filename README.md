# Vixrola Backend

FastAPI + `yt-dlp` backend API for downloading videos from:
- **Instagram**
- **Facebook**
- **Pinterest**
- **Twitter / X**
- **TikTok**

## Endpoints

- `GET /health` — Health check
- `POST /api/info` — Fetch video metadata & available formats
  ```json
  { "url": "https://www.instagram.com/reel/..." }
  ```
- `POST /api/download` — Download & stream video as MP4
  ```json
  { "url": "https://www.tiktok.com/@user/video/...", "format_id": "optional" }
  ```
- `GET /docs` — Interactive Swagger UI

## Local Run

```bash
pip install -r requirements.txt
uvicorn main:app --reload --port 8080
```

## Deploy to Google Cloud Run

```bash
gcloud run deploy vixrola-backend \
  --source . \
  --project vixrola-backend \
  --region us-east1 \
  --allow-unauthenticated
```

## Environment Variables

- `ALLOWED_ORIGINS` — Comma-separated CORS origins (default: `*`)
- `PORT` — Server port (default: `8080`)
