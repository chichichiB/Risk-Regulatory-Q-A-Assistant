// Thin client for the FastAPI routes in src/risk_qa/api.py.
const BASE = "/api";

export async function fetchReadiness(signal) {
  try {
    const res = await fetch(`${BASE}/ready`, { signal });
    // /ready returns a ReadinessReport for both 200 and 503.
    return await res.json();
  } catch (err) {
    if (err.name === "AbortError") throw err;
    return { ready: false, reasons: ["API is unreachable. Start it with `docker compose up -d api`."] };
  }
}

// Returns an AnswerResult-shaped object. Transport and validation failures are
// folded into status "service_error" so the UI renders one response shape.
export async function ask({ question, authority, asOf, responseLanguage }, signal) {
  const body = { question };
  if (authority) body.authority = authority;
  if (asOf) body.as_of = asOf;
  if (responseLanguage) body.response_language = responseLanguage;

  let res;
  try {
    res = await fetch(`${BASE}/ask`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal,
    });
  } catch (err) {
    if (err.name === "AbortError") throw err;
    return localError("Could not reach the API. Is it running on 127.0.0.1:8000?");
  }

  const data = await res.json().catch(() => null);
  if (res.status === 422) return localError(`Request rejected: ${formatDetail(data?.detail)}`);
  if (data && typeof data.status === "string") return data;
  return localError(`Unexpected response (HTTP ${res.status}).`);
}

function formatDetail(detail) {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) return detail.map((d) => d.msg).join("; ");
  return "invalid input";
}

function localError(reason) {
  return { status: "service_error", reason, claims: [], citations: [], answer_text: "", trace_id: null };
}
