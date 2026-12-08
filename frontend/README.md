# CineStage Director frontend

The Director workspace is a React + TypeScript + Vite application. It deliberately consumes CelStudio's native Series/Episode APIs rather than introducing a parallel Stage or timeline model.

## Run locally

Terminal 1 — start the backend API:

```bash
cd backend
pip install -e ".[dev]"
cinestage-api
```

Provision the pinned CelStudio runtime and configure trusted Series roots and an execution authenticator in the host application before using protected routes. The stock development API intentionally fails closed for protected Series endpoints until these services are configured.

Terminal 2 — start the frontend:

```bash
cd frontend
npm install
npm run dev
```

Open the Vite URL printed in the terminal. The development server proxies `/api` and `/health` to `http://127.0.0.1:8000`.

## Current vertical slice

- Connect to a trusted Series and Episode using their IDs.
- Load the native compiled Episode timeline and the pinned CelStudio action catalogue.
- Select shots from the native shot order.
- Render the selected shot through the native CelStudio Stage frame endpoint.
- Inspect duration, action count and revision metadata.

The optional bearer token is held only in page memory and is never persisted. The host must supply a real token from its configured authentication system.

This increment is intentionally read-only. Timeline edits, action parameter forms, save/conflict handling, generation job controls and editorial export will be added only after their corresponding native/API contracts are integrated and tested.
