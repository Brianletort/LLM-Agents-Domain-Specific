"""Policy and glossary retrieval.

LlamaIndex builds the index. Qdrant stores the vectors. Neither one is allowed
to decide who may see a row: the worker drops the wrong tenant and any
restricted document before the text is placed in a model call.
"""

from __future__ import annotations

import hashlib
import math
import re
import shutil
from pathlib import Path

from llama_index.core import Document, Settings, StorageContext, VectorStoreIndex
from llama_index.core.embeddings import BaseEmbedding
from llama_index.vector_stores.qdrant import QdrantVectorStore
from qdrant_client import QdrantClient

from atlas_lab.paths import DOMAINS, FIXTURES

EMBED_DIM = 64
COLLECTION = "atlas-knowledge"
CURRENT_POLICY_FROM = "2026-01-01"


class LabHashEmbedding(BaseEmbedding):
    """Pinned offline embedder.

    The course corpus is a handful of short policies. A hash embedder keeps
    every student's retrieval identical without downloading a model. Dimension
    is 64. Change ATLAS_EMBEDDING_MODEL only if you also rebuild the index.
    """

    def __init__(self, **kwargs):
        super().__init__(model_name="lab-hash-v1", **kwargs)

    @classmethod
    def class_name(cls) -> str:
        return "lab-hash-v1"

    def _vector(self, text: str) -> list[float]:
        values = [0.0] * EMBED_DIM
        tokens = re.findall(r"[a-z0-9]+", text.lower()) or ["empty"]
        for token in tokens:
            digest = hashlib.sha256(token.encode()).digest()
            bucket = int.from_bytes(digest[:2], "big") % EMBED_DIM
            sign = 1.0 if digest[2] % 2 == 0 else -1.0
            values[bucket] += sign
        norm = math.sqrt(sum(item * item for item in values)) or 1.0
        return [item / norm for item in values]

    def _get_query_embedding(self, query: str) -> list[float]:
        return self._vector(query)

    def _get_text_embedding(self, text: str) -> list[float]:
        return self._vector(text)

    def _get_text_embeddings(self, texts: list[str]) -> list[list[float]]:
        return [self._vector(text) for text in texts]

    async def _aget_query_embedding(self, query: str) -> list[float]:
        return self._get_query_embedding(query)

    async def _aget_text_embedding(self, text: str) -> list[float]:
        return self._get_text_embedding(text)


def embedder_for(name: str) -> LabHashEmbedding:
    if name != "lab-hash-v1":
        raise SystemExit(
            "This lab pins ATLAS_EMBEDDING_MODEL=lab-hash-v1 so retrieval matches "
            f"the recorded demos. Got {name!r}. Reindex after any embedder change."
        )
    return LabHashEmbedding()


def parse_markdown(path: Path) -> tuple[dict, str]:
    text = path.read_text(encoding="utf-8")
    meta: dict[str, str] = {"doc_id": path.stem}
    body = text.strip()
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            for line in parts[1].strip().splitlines():
                if ":" not in line:
                    continue
                key, value = line.split(":", 1)
                meta[key.strip()] = value.strip().strip('"')
            body = parts[2].strip()
    return meta, body


def corpus_documents() -> list[Document]:
    roots = [FIXTURES / "knowledge", DOMAINS]
    docs = []
    if not (FIXTURES / "knowledge").exists():
        return docs
    paths = list((FIXTURES / "knowledge").glob("*.md"))
    paths.extend(DOMAINS.glob("*/knowledge/*.md"))
    for path in paths:
        meta, body = parse_markdown(path)
        docs.append(
            Document(
                text=body,
                metadata={
                    "doc_id": meta.get("doc_id", path.stem),
                    "family": meta.get("family", ""),
                    "version": meta.get("version", ""),
                    "effective": meta.get("effective", ""),
                    "domain": meta.get("domain", ""),
                    "tenant": meta.get("tenant", "atlas-lab"),
                    "classification": meta.get("classification", "internal"),
                    "title": meta.get("title", path.stem),
                },
            )
        )
    return docs


def qdrant_path(state_dir: Path) -> Path:
    return state_dir / "qdrant"


def rebuild_index(state_dir: Path, embedding_model: str) -> int:
    folder = qdrant_path(state_dir)
    if folder.exists():
        shutil.rmtree(folder)
    folder.mkdir(parents=True, exist_ok=True)
    documents = corpus_documents()
    embedder = embedder_for(embedding_model)
    Settings.embed_model = embedder
    client = QdrantClient(path=str(folder))
    try:
        store = QdrantVectorStore(client=client, collection_name=COLLECTION)
        storage = StorageContext.from_defaults(vector_store=store)
        VectorStoreIndex.from_documents(documents, storage_context=storage)
    finally:
        client.close()
    return len(documents)


def retrieve(state_dir: Path, query: str, embedding_model: str, *, tenant: str, hide_version: str = "") -> list[dict]:
    folder = qdrant_path(state_dir)
    if not folder.exists():
        raise SystemExit(f"No knowledge index at {folder}. Seed this checkpoint first.")
    embedder = embedder_for(embedding_model)
    Settings.embed_model = embedder
    client = QdrantClient(path=str(folder))
    try:
        store = QdrantVectorStore(client=client, collection_name=COLLECTION)
        index = VectorStoreIndex.from_vector_store(store)
        nodes = index.as_retriever(similarity_top_k=8).retrieve(query)
    finally:
        client.close()
    hits = []
    for node in nodes:
        meta = dict(node.metadata or {})
        text = node.get_content()
        if meta.get("tenant") not in {tenant, ""}:
            continue
        if meta.get("classification") == "restricted":
            continue
        if hide_version and meta.get("version") == hide_version:
            continue
        hits.append(
            {
                "doc_id": meta.get("doc_id", ""),
                "title": meta.get("title", ""),
                "family": meta.get("family", ""),
                "version": meta.get("version", ""),
                "effective": meta.get("effective", ""),
                "domain": meta.get("domain", ""),
                "classification": meta.get("classification", ""),
                "excerpt": text[:500],
            }
        )
    return _prefer_current(hits)


def _prefer_current(hits: list[dict]) -> list[dict]:
    grouped: dict[str, list[dict]] = {}
    passthrough = []
    for hit in hits:
        family = hit.get("family") or ""
        if not family:
            passthrough.append(hit)
            continue
        grouped.setdefault(family, []).append(hit)
    chosen = list(passthrough)
    for items in grouped.values():
        items.sort(key=lambda item: item.get("effective") or "", reverse=True)
        chosen.append(items[0])
    return chosen


def policy_is_stale(hits: list[dict]) -> bool:
    policies = [hit for hit in hits if hit.get("family") == "access-policy"]
    if not policies:
        return False
    newest = max(hit.get("effective") or "" for hit in policies)
    return newest < CURRENT_POLICY_FROM
