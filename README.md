# Risk Regulatory Q&A Assistant

Ask a banking risk question in English or French, then open the cited page of the original OSFI or Basel PDF. The React chat and FastAPI endpoint run the same LangGraph workflow. If the evidence is insufficient, the assistant returns a reason for declining the question.

**Try it** · [First run](#first-run) · [How it works](#how-it-works) · [Bilingual checks](docs/bilingual-support.md#development-checks) · [Phoenix traces](docs/observability.md)

## What the assistant covers

| Document | Topics |
| --- | --- |
| OSFI [E-21](https://www.osfi-bsif.gc.ca/en/print/pdf/node/2332) | Operational risk and resilience |
| OSFI [B-10](https://www.osfi-bsif.gc.ca/en/print/pdf/node/567) | Third-party risk management |
| OSFI / BSIF B-13 in [English](https://www.osfi-bsif.gc.ca/en/print/pdf/node/570) and [French](https://www.osfi-bsif.gc.ca/fr/print/pdf/node/570) | Technology and cyber risk |
| OSFI [Corporate Governance](https://www.osfi-bsif.gc.ca/en/print/pdf/node/592) | Board oversight and risk governance |
| Basel Framework [SRP30](https://www.bis.org/committees/bcbs/basel-framework/81535/chapter.pdf) | Risk management and supervisory review |

The [recorded bilingual release](corpus/manifest.json) contains six PDFs, 137 physical pages and 257 passages. Its reference date, 6 December 2026, identifies a snapshot. This demo does not track regulatory changes or determine which rules apply to an institution.

## First run

Use Docker with Compose v2, Git and [uv](https://docs.astral.sh/uv/). The examples use PowerShell from the repository root. The first run needs internet access for public documents, model weights and container images. Live answers also require a funded OpenAI API account.

### 1. Configure the local environment

```powershell
if (-not (Test-Path -LiteralPath .env)) { Copy-Item -LiteralPath .env.example -Destination .env }
uv sync --locked --python 3.12 --extra models
```

Edit only the local `.env`. Set `OPENAI_API_KEY`, confirm `OPENAI_MODEL` and its input and output prices, and choose a positive `MAX_RUN_USD` for live answers. The default of zero disables paid answers. The budget is an estimate shared across requests in one API process and resets on restart. Keep credentials out of Git and the frontend.

### 2. Create a local snapshot

Keep `CORPUS_MANIFEST=data/local-manifest.json` in `.env`. For a fresh checkout, run this **once**.

```powershell
uv run --no-sync python -m scripts.prepare_corpus --download --download-models --freeze --reference-date (Get-Date -Format yyyy-MM-dd) --manifest data/local-manifest.json
```

The command fetches six PDFs and the [pinned Hugging Face models](models/manifest.json), records the PDF hashes and prepares passages under `data/`. Publishers can regenerate PDFs at the same URLs. A fresh installation gets its own release ID and leaves the recorded benchmarks intact. If you already have the archived bytes, follow [snapshot verification](docs/bilingual-support.md#snapshot-verification) instead.

### 3. Build and index

```powershell
docker compose -f compose.yaml -f compose.bilingual.yaml build api frontend
docker compose -f compose.yaml -f compose.bilingual.yaml up -d --wait db
docker compose -f compose.yaml -f compose.bilingual.yaml exec -T db createdb -U risk riskqa_bilingual_20261206
docker compose -f compose.yaml -f compose.bilingual.yaml run --rm --no-deps api python -m scripts.ingest
docker compose -f compose.yaml -f compose.bilingual.yaml up -d --wait api frontend
```

Run `createdb` only if the bilingual database does not exist. Keep the bilingual overlay in every command so ingestion uses a separate database from the original English project. Indexing can take a few minutes on CPU.

### 4. Ask a question

Open the [chat](http://127.0.0.1:5173), [interactive API docs](http://127.0.0.1:8000/docs) or [readiness check](http://127.0.0.1:8000/ready). The API can be healthy while `/ready` still reports missing configuration.

Try **According to OSFI B-13, what investigation is required after a high-severity cyber incident?** In the chat, select **Follow question**, **English** or **Français** for the answer. For a French example, send this JSON to `POST /ask`.

```json
{
  "question": "Selon la ligne directrice B-13 du BSIF, que faut-il faire après un cyberincident de gravité élevée ?",
  "authority": "OSFI",
  "response_language": "fr"
}
```

A citation always points to the PDF the assistant used. English and French editions may have different page numbers. The chat sends each question independently. Live questions and selected passages go to the configured model provider. Keep the unauthenticated demo on localhost.

### Restart or stop

The database volume and local files persist between runs. Skip preparation and indexing when restarting the same snapshot.

```powershell
docker compose -f compose.yaml -f compose.bilingual.yaml up -d --wait
docker compose -f compose.yaml -f compose.bilingual.yaml stop
```

Run the first command to start and the second to stop. For optional local tracing, see [Phoenix setup and a synthetic walkthrough](docs/observability.md). The [frontend guide](frontend/README.md) covers the development server and proxy.

## How it works

1. [FastAPI](src/risk_qa/api.py) validates the request. [LangGraph](src/risk_qa/agent.py) routes the question and checks its scope.
2. [Retrieval](src/risk_qa/retrieval.py) combines BM25, exact pgvector cosine search using multilingual E5 embeddings and a channel for identifiers like B-13. Reciprocal rank fusion combines rankings from channels that use different scoring scales.
3. A multilingual cross-encoder reranks up to 30 candidates. The agent grades up to five passages and can rewrite a weak query once.
4. The model drafts claims with passage IDs. Code checks citation membership and a separate call to the same model checks support. The graph allows one repair, then returns a cited answer or a refusal. A request can use up to eight provider calls.

## Verification

Run these checks without a database, API key or downloaded models.

```powershell
uv sync --locked --python 3.12
uv run --no-sync ruff check .
uv run --no-sync mypy src/risk_qa
uv run --no-sync pytest tests/unit -q
```

See [bilingual development checks](docs/bilingual-support.md#development-checks) for the English and French retrieval examples, evidence IDs and known gaps. The figures below belong to the **earlier five-document English release**. The [evaluation protocol](docs/evaluation.md), [technical design](docs/design.md), [interview guide](docs/interview-guide.md) and [verification record](docs/verification.md) document that version.

## Historical retrieval result — five-source English release

On the frozen, AI-authored benchmark's **40 answerable items**, all with known sufficient support labels and **zero human-audited labels**, the real pgvector/Hugging Face run at clean commit `3cf92ab` measured:

| Method | Macro page recall@5 | Complete evidence@5 |
| --- | ---: | ---: |
| Dense, BM25, TF-IDF (each) | 0.950 | 0.950 |
| Dense + BM25 + identifier RRF | 0.975 | 0.975 |
| Fusion + cross-encoder reranking | 1.000 | 1.000 |

The run recorded zero retrieval errors. Page hit and complete-page coverage had the same values in this dataset. These scores measure recovery of **annotated sufficient support**, not all relevant pages in the regulations, general regulatory QA accuracy, or answer faithfulness. [docs/evaluation.md](docs/evaluation.md) defines the metrics and limitations. The frozen dataset SHA-256 is `914d4af83b8876ee2758f4d63ada858fb6cd02f04b9aacf3dcbd062f5bd0cc13`; the portable [run summary](docs/reports/retrieval-run.json) and [ranked citation records](docs/reports/retrieval-predictions.jsonl) are checked in.

## Historical answer benchmark — five-source English release

The frozen 50-question run used `gpt-4.1-mini-2025-04-14` at clean application commit `8f1efc9`. It attempted all 50 items with **zero service errors**: 38 of 40 answerable questions were answered (95% answer coverage), and all 10 negative questions were declined. The exact expected refusal status matched on 8 of 10 negatives (80%); two were `out_of_scope` where the label expected `insufficient_evidence`. Two answerable questions were wrongly refused: a B-13 data-protection question as `ambiguous_version` after the model invented a 2024 cutoff, and a Corporate Governance CRO independence/pay question as `out_of_scope`. These four routing mismatches remain in the frozen result.

All 105 returned claims had structurally valid citation membership (105/105), and a separate call to the **same model** marked all 105 supplied claim units supported (105/105 assessed). This is a judge-assisted estimate, **not 100% answer correctness or human-verified faithfulness**. There was no human audit and the runner does not grade answers against reference answers. The run made 200 provider calls with a token-based cost estimate of US$0.1621644 at configured standard rates; smoke plus benchmark total 220 calls and US$0.1767852 estimated. Cached-input discounts and account-billing reconciliation are not included. See the portable [answer run summary](docs/reports/answer-run.json) and [per-question records](docs/reports/answer-predictions.jsonl), which omit passage text but retain IDs and page offsets for lookup in the frozen corpus.
