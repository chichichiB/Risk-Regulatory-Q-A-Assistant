# English and French question answering

[Run the assistant](../README.md#first-run) with five English PDFs and the French edition of OSFI/BSIF B-13, [*Gestion du risque lié aux technologies et du cyberrisque*](https://www.osfi-bsif.gc.ca/fr/print/pdf/node/570). Select `OSFI` for both OSFI and BSIF. The two names refer to the same regulator.

## Choosing a language

The chat's **Answer language** control maps to `response_language` on `POST /ask`. Omit the field to let the model follow the question, or send `"en"` or `"fr"` to request a specific language. The interface labels stay in English. An explicit choice also localizes the agent's fixed refusal messages. Without an explicit choice, fixed messages such as the date check default to English.

The answer language does not filter the evidence. A French answer can cite an English page. Check the cited document ID, physical page and text before relying on a translated claim.

## Snapshot verification

The [recorded manifest](../corpus/manifest.json) identifies release `9ce3f632c6507384d4ca2988`, assembled on 6 December 2026. It has six PDFs, 137 physical pages and 257 passages. The French B-13 has 27 pages and its own ID, `osfi-b13-fr`. Each source has a SHA-256 digest. The reference date identifies the snapshot. A request with a different `as_of` date returns `ambiguous_version` before any model calls.

Git contains source metadata and hashes. PDFs, model weights and local manifests stay under ignored `data/`. On 12 December 2026, fresh downloads of all six PDFs differed in SHA-256 from the recorded release. Preserve the exact PDF files alongside the corresponding manifest if you need to reproduce a run.

- For a new installation, follow the [first-run instructions](../README.md#first-run). To recheck the same local files, use `uv run --no-sync python -m scripts.prepare_corpus --manifest data/local-manifest.json --verify-only` with the cached models.
- To use the recorded bilingual release, install the models extra as in the first-run instructions, restore the matching six PDFs in `data/raw/` and set `CORPUS_MANIFEST=corpus/manifest.json` in `.env`. Run the following command before building and indexing.

```powershell
uv run --no-sync python -m scripts.prepare_corpus --download-models --verify-only
```

If the hashes differ, use a separate local snapshot. The [original English archive](../corpus/releases/fa82be6139b9eb4af71bce55/) preserves the earlier manifest, source list and model revisions. Reproduction requires the matching five PDF files and the historical code described in the [verification record](verification.md).

## Retrieval and answer behavior

The release pins [`intfloat/multilingual-e5-small`](https://huggingface.co/intfloat/multilingual-e5-small) at revision `614241f622f53c4eeff9890bdc4f31cfecc418b3`. It uses `query: ` for English and French questions and `passage: ` for English and French source chunks. The release pins [`cross-encoder/mmarco-mMiniLMv2-L12-H384-v1`](https://huggingface.co/cross-encoder/mmarco-mMiniLMv2-L12-H384-v1) at revision `1427fd652930e4ba29e8149678df786c240d8825`. This replaces the English-only embedding and reranker pair for the new assembly. All six PDFs must be embedded again with the new passage prefix and model; the existing pgvector schema still fits the 384-dimensional vectors. Token limits are checked after prefixes are added, so a passage cannot be silently truncated during embedding.

BM25 and exact pgvector search retrieve candidates from the same active release, reciprocal rank fusion combines their ranks, and the cross-encoder reranks a bounded set. Multilingual embeddings allow a French question to retrieve an English passage and an English question to retrieve the French B-13 passage. This is a capability to test, not a guarantee of equivalent translation or equal retrieval quality. The French and English B-13 PDFs have separate source IDs, hashes and physical page numbers; citations must never be swapped between them.

The prompt version is `regulatory-evidence-bilingual-v3`. It treats **BSIF as the French name of OSFI**, not a second authority. In the API/frontend, choose `OSFI` for either name; the frontend control labels remain English. A question explicitly comparing OSFI and Basel can use the comparison route, but the two authorities require independent cited support. The bounded graph, structural citation checks, same-model semantic verdict, refusal states and provider-call limit remain in place. Cross-language paraphrase can lose regulatory qualifiers, so a cited page and a model support verdict are not a human factual audit.

## Development checks

The [smoke report](reports/bilingual-smoke.json) records six retrieval queries and two live answers for release `9ce3f632c6507384d4ca2988`. It includes ranked document IDs, page numbers and passage IDs. No human expert assessed these answers.

| Check | Observation |
| --- | --- |
| Three French questions | Each retrieved its target French page within the top five passages. |
| Three English questions | None retrieved the designated French page. English evidence can still answer an English question. The access-control query missed both B-13 editions and retrieved B-10 and Corporate Governance. |
| High-severity cyber incident in both languages | The French answer cited French B-13 page 26. The English answer cited English B-13 page 23. Each used four provider calls. |

These examples check retrieval and citation paths. The [historical benchmark](evaluation.md) uses five English PDFs and different models. Assessing bilingual quality requires separately reviewed labels for both languages, including cases where either edition would be acceptable.

With the stack running and the local manifest matching the API, run the following from the repository root. The tests exercise production assets, the Nginx proxy, input validation and English and French date refusals without paid model calls. The date cases skip if the API is unready.

```powershell
$env:TEST_API_URL = "http://127.0.0.1:8000"
$env:TEST_FRONTEND_URL = "http://127.0.0.1:5173"
uv run --no-sync pytest tests/integration/test_compose.py tests/integration/test_frontend.py -q
```
