# Frontend deployment on Vercel

This repository deploys only the `frontend/` directory to Vercel.  The
FastAPI backend, PostgreSQL, MinIO, Qdrant, MLflow, and the worker remain
separate services; do not place their credentials in Vercel frontend
variables.

## Vercel project settings

| Setting | Value |
| --- | --- |
| Root Directory | `frontend` |
| Build Command | `npm run build` |
| Output Directory | `dist` |
| Install Command | `npm ci` |

Create the frontend environment variable below for Production (and Preview
when a preview should use the shared API):

```text
VITE_API_BASE_URL=https://<your-HTTPS-backend>/api
```

`VITE_*` values are bundled into browser JavaScript.  Never use them for
`ADMIN_API_KEY`, Gemini credentials, database URLs, S3/MinIO credentials, or
any other backend secret.

`frontend/vercel.json` rewrites unknown paths to `index.html`, so React Router
routes such as `/weather`, `/documents`, and `/conversations` work on a direct
visit or refresh.

## Backend pairing

The public backend must be HTTPS and configured with the exact Vercel origin,
for example:

```text
CORS_ORIGINS=https://your-project.vercel.app
```

For multiple allowed origins, use the backend setting's documented
comma-separated list.  Deploy the frontend only after `/health` and the API
under `/api` are reachable through the backend HTTPS URL.  This document does
not publish a Vercel project.
