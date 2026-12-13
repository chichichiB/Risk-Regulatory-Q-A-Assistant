# Risk Regulatory Q&A frontend

The React chat UI runs in a separate Nginx container. It calls `/api/ready` and
`/api/ask` on the same origin. Nginx forwards these to the `api` service on the
Docker network. API keys and spending limits stay in the backend.

Complete the [first-run steps](../README.md#first-run) to prepare the PDFs, models and database. To restart the app from the repository root, run

```powershell
docker compose -f compose.yaml -f compose.bilingual.yaml up -d --build
```

The bilingual overlay selects `riskqa_bilingual_20261206` and preserves the historical
English `riskqa` database. See [the bilingual guide](../docs/bilingual-support.md)
before initial ingestion. Add `-f compose.phoenix.yaml` after the bilingual overlay
to include optional local tracing.

Open [the chat UI](http://127.0.0.1:5173),
[API documentation](http://127.0.0.1:8000/docs), or
[Phoenix](http://127.0.0.1:6006). Keep Docker Desktop running. The frontend and API
have separate containers and health checks. The frontend follows Docker DNS when
the API is recreated, and allows 150 seconds for the backend's bounded answer run.

To rebuild only the frontend while the backend is running:

```powershell
docker compose -f compose.yaml -f compose.bilingual.yaml up -d --build --no-deps frontend
```

Choose **Follow question**, **English**, or **Français** under **Answer language**.
Interface labels stay English; citations always identify the original source PDF.

For a check with no paid model call, choose OSFI, set **As of** to `2025-01-01`,
and submit a question. The backend should return **Ambiguous version** with the
frozen-date explanation and a trace ID. Clear the date to use the frozen corpus
normally; ordinary questions can call the configured paid model.

The explicit integration tests use the same zero-model-call date check:

```powershell
$env:TEST_FRONTEND_URL="http://127.0.0.1:5173"
python -m pytest tests/integration/test_frontend.py -q
```

Local development still uses `npm ci` and `npm run dev` from this folder. The
existing Vite proxy targets `http://127.0.0.1:8000`; set `RISK_QA_API` if developing
against another API address. Production Docker builds use the Nginx proxy.
