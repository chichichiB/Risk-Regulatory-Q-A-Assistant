# Local observability with Phoenix

Phoenix runs on this computer alongside the API and stores traces in a persistent Docker volume. No hosted account or vendor API key is needed for this local setup. Open the [Phoenix dashboard](http://127.0.0.1:6006) and the [question API](http://127.0.0.1:8000/docs).

Complete the [first-run steps](../README.md#first-run), then start the application with the Phoenix overlay from the repository root.

```powershell
docker compose -f compose.yaml -f compose.bilingual.yaml -f compose.phoenix.yaml up -d --build
```

The Phoenix overlay enables tracing for the API and points it at Phoenix inside Docker. Keep `compose.bilingual.yaml` in the command to select the isolated bilingual database and preserve the historical English database's active release. It exposes the dashboard only on this computer's loopback interface. Authentication is disabled for this local demo. Phoenix web analytics and automatic external-resource loading are disabled. Trace storage survives container restarts in `phoenix_data`.

To check the complete agent graph without an OpenAI call, corpus database query, or model download:

```powershell
docker compose -f compose.yaml -f compose.bilingual.yaml -f compose.phoenix.yaml exec api python -m scripts.observe_smoke
```

In Phoenix, select `risk-regulatory-qa` and open traces named `synthetic_smoke.normal`, `synthetic_smoke.rewrite_and_repair`, or `synthetic_smoke.provider_failure`. These use a synthetic passage and deterministic structured model results. The first two should answer; the failure case should return `service_error`. The output identifies 4, 8, and 1 scripted model steps, respectively, and zero paid provider calls. These traces demonstrate the workflow and its error paths; they do not measure model quality or represent real LLM token usage or cost. Raw OpenAI response instrumentation is covered separately by offline tests.

For ordinary API questions, the request, graph nodes, and real OpenAI calls appear under the same project. Traces contain the question, prompts, retrieved passage text, model output, and verification results. This project's passages are public regulations, but the question may still contain private information. Credentials and application settings are excluded from the trace payloads. Tracing failures do not change answer behavior or the existing provider-call and spending limits. This integration does not enable automatic model-based evaluations.

To restart or stop the application while retaining stored traces:

```powershell
docker compose -f compose.yaml -f compose.bilingual.yaml -f compose.phoenix.yaml restart
docker compose -f compose.yaml -f compose.bilingual.yaml -f compose.phoenix.yaml stop
```

To return to the application without tracing, recreate the API with the base and bilingual configurations, then stop the collector:

```powershell
docker compose -f compose.yaml -f compose.bilingual.yaml up -d --no-deps --force-recreate api
docker compose -f compose.yaml -f compose.bilingual.yaml -f compose.phoenix.yaml stop phoenix
```

For a Python process running directly on the host, set `PHOENIX_TRACING=true`, `PHOENIX_ENDPOINT=http://127.0.0.1:6006/v1/traces`, and `PHOENIX_PROJECT=risk-regulatory-qa` in its local `.env`. Set `PHOENIX_TRACING=false` to disable it. The Phoenix overlay explicitly enables tracing, so omit that overlay as shown above to turn it off for the API container.

Phoenix uses the [Elastic License 2.0](https://github.com/Arize-ai/phoenix/blob/main/LICENSE). See the official [Docker setup](https://arize.com/docs/phoenix/self-hosting/deployment-options/docker), [self-hosting storage options](https://arize.com/docs/phoenix/self-hosting/deploying-phoenix), and [telemetry controls](https://github.com/Arize-ai/phoenix#telemetry).
