"""Download approved sources explicitly, then freeze or verify their provenance."""

import argparse
import hashlib
import json
from datetime import UTC, date, datetime
from pathlib import Path

import httpx
import pypdf
from pypdf import PdfReader

from risk_qa.contracts import CorpusManifest, SourceSpec
from risk_qa.corpus import chunk_pages, extract_pages, file_hash, load_manifest, verify_snapshot


def build_sources(documents, root, previous=None):
    """Reuse verified frozen source records when extending a release."""
    frozen = {s.doc_id: s for s in previous.sources} if previous else {}
    if not set(frozen).issubset({s["id"] for s in documents}):
        raise ValueError("An extension must retain all previous sources")
    sources = []
    for source in documents:
        path = root / f"{source['id']}.pdf"
        if source["id"] in frozen:
            spec = frozen[source["id"]]
            for key in ("title", "authority", "source_url", "pdf_url", "language"):
                if source.get(key, "en" if key == "language" else None) != getattr(spec, key):
                    raise ValueError(f"Frozen source metadata changed: {source['id']} {key}")
            verify_snapshot(spec, path)
        else:
            spec = SourceSpec(
                doc_id=source["id"], title=source["title"], authority=source["authority"],
                source_url=source["source_url"], pdf_url=source["pdf_url"],
                sha256=file_hash(path), page_count=len(PdfReader(path).pages),
                retrieved_at=datetime.now(UTC).isoformat(),
                published_at=source.get("published_at"), effective_from=source.get("effective_from"),
                effective_to=source.get("effective_to"), language=source.get("language", "en"),
            )
        sources.append(spec)
    return sources


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--download", action="store_true")
    parser.add_argument("--freeze", action="store_true")
    parser.add_argument("--verify-only", action="store_true")
    parser.add_argument("--snapshot-dir", type=Path, default=Path("data/raw"))
    parser.add_argument("--download-models", action="store_true")
    parser.add_argument("--manifest", type=Path, default=Path("corpus/manifest.json"))
    parser.add_argument("--sources", type=Path, default=Path("corpus/sources.json"))
    parser.add_argument("--model-manifest", type=Path, default=Path("models/manifest.json"))
    parser.add_argument("--extend-from", type=Path,
                        help="Preserve provenance from this previous manifest when freezing a new path")
    parser.add_argument("--reference-date", type=date.fromisoformat,
                        help="Required with --freeze; snapshot assembly date, not legal applicability")
    args = parser.parse_args()
    if args.freeze and not args.reference_date:
        parser.error("--freeze requires --reference-date YYYY-MM-DD")
    if args.extend_from and not args.freeze:
        parser.error("--extend-from requires --freeze")
    root = args.snapshot_dir
    root.mkdir(parents=True, exist_ok=True)
    config = json.loads(args.sources.read_text(encoding="utf-8"))
    manifest_path = args.manifest
    existing = load_manifest(manifest_path) if manifest_path.exists() else None
    if args.freeze and existing:
        raise ValueError("A manifest already exists; refusing to replace the frozen release")
    previous = load_manifest(args.extend_from) if args.extend_from else None
    known = {s.doc_id: s for s in (existing or previous).sources} if existing or previous else {}
    if args.download:
        for source in config["documents"]:
            dest = root / f"{source['id']}.pdf"
            if dest.exists():
                continue
            response = httpx.get(source["pdf_url"], follow_redirects=True, timeout=90)
            response.raise_for_status()
            if not response.content.startswith(b"%PDF") or len(response.content) > 30_000_000:
                raise ValueError("Expected an official PDF smaller than 30 MB")
            temp = dest.with_suffix(".download")
            temp.write_bytes(response.content)
            if source["id"] in known:
                verify_snapshot(known[source["id"]], temp)
            temp.replace(dest)
            print(f"Downloaded {source['id']}: {len(response.content)} bytes")
    model_path = args.model_manifest
    if args.download_models:
        from huggingface_hub import HfApi, snapshot_download

        if model_path.exists():
            models = json.loads(model_path.read_text(encoding="utf-8"))
        else:
            ids = {"embedding": "BAAI/bge-small-en-v1.5",
                   "reranker": "cross-encoder/ms-marco-MiniLM-L6-v2"}
            models = {k: {"id": v, "revision": HfApi().model_info(v).sha} for k, v in ids.items()}
            model_path.parent.mkdir(exist_ok=True)
            model_path.write_text(json.dumps(models, indent=2) + "\n", encoding="utf-8")
        for model in models.values():
            snapshot_download(model["id"], revision=model["revision"], cache_dir="data/models",
                              allow_patterns=["*.json", "*.txt", "*.model", "*.safetensors", "1_Pooling/*"],
                              ignore_patterns=["onnx/*", "openvino/*"])
            print(f"Cached {model['id']} at {model['revision']}")
    if args.freeze:
        models = json.loads(model_path.read_text(encoding="utf-8"))
        sources = build_sources(config["documents"], root, previous)
        payload = dict(reference_date=args.reference_date.isoformat(), sources=[s.model_dump() for s in sources],
                       extraction_version=f"pypdf-{pypdf.__version__}-layout-v1",
                       chunk_tokens=320, overlap_tokens=40,
                       model_revisions={k: v["revision"] for k, v in models.items()})
        release = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:24]
        existing = CorpusManifest(release_id=release, **payload)
        manifest_path.parent.mkdir(parents=True, exist_ok=True)
        manifest_path.write_text(existing.model_dump_json(indent=2) + "\n", encoding="utf-8")
    if args.verify_only or args.freeze:
        manifest = load_manifest(manifest_path)
        pages = [page for s in manifest.sources for page in extract_pages(s, root / f"{s.doc_id}.pdf")]
        from risk_qa.tokenization import TokenLimits

        limits = TokenLimits(model_path, Path("data/models"))
        chunks = chunk_pages(pages, limits.count, manifest.chunk_tokens, manifest.overlap_tokens)
        prepared = Path("data/prepared")
        prepared.mkdir(parents=True, exist_ok=True)
        for name, records in [("pages", pages), ("passages", chunks)]:
            (prepared / f"{name}.jsonl").write_text(
                "\n".join(p.model_dump_json() for p in records) + "\n", encoding="utf-8")
        print(f"Verified {len(manifest.sources)} PDFs, {len(pages)} pages, {len(chunks)} chunks; release {manifest.release_id}")


if __name__ == "__main__":
    main()
