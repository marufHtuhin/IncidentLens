"""Chroma knowledge-base retrieval.

Uses a deterministic hash-based embedding function (no model download, no
API key, works fully offline). Tokens are hashed into a fixed 384-dim
vector and L2-normalised — good enough for keyword-style retrieval over
short runbooks/postmortems. Swap in a real embedding model later by
replacing ``HashEmbeddingFunction`` only.
"""

import hashlib
import math
import re

import chromadb

from . import config
from .seed_data import KB_DOCS

DIM = 384
_TOKEN_RE = re.compile(r"[a-z0-9]+")


class HashEmbeddingFunction(chromadb.EmbeddingFunction):
    """Deterministic bag-of-words embedding via MD5 token hashing."""

    def __init__(self, dim: int = DIM):
        self.dim = dim

    def __call__(self, input: list[str]) -> list[list[float]]:  # noqa: A002
        vectors = []
        for text in input:
            vec = [0.0] * self.dim
            for token in _TOKEN_RE.findall(text.lower()):
                idx = int(hashlib.md5(token.encode()).hexdigest(), 16) % self.dim
                vec[idx] += 1.0
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            vectors.append([v / norm for v in vec])
        return vectors

    def name(self) -> str:
        return "incidentlens-hash-embedding"

    def get_config(self) -> dict:
        return {"dim": self.dim}

    @classmethod
    def build_from_config(cls, config: dict) -> "HashEmbeddingFunction":
        return cls(dim=config.get("dim", DIM))


def get_client() -> chromadb.PersistentClient:
    return chromadb.PersistentClient(path=str(config.CHROMA_DIR))


def get_collection():
    client = get_client()
    return client.get_or_create_collection(
        name=config.KB_COLLECTION,
        embedding_function=HashEmbeddingFunction(),
    )


def chunk_text(text: str, size: int = 600, overlap: int = 100) -> list[str]:
    """Simple char-window chunking with overlap; keeps citations short."""
    chunks, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        chunks.append(text[start:end].strip())
        if end == len(text):
            break
        start = end - overlap
    return chunks


def build_kb() -> dict:
    """(Re)build the knowledge base from seed runbooks/postmortems."""
    client = get_client()
    # Full rebuild keeps seeding idempotent (delete(where={}) is rejected
    # by chromadb >= 1.x, so drop and recreate the collection instead).
    try:
        client.delete_collection(config.KB_COLLECTION)
    except Exception:
        pass
    collection = client.get_or_create_collection(
        name=config.KB_COLLECTION,
        embedding_function=HashEmbeddingFunction(),
    )
    ids, docs, metadatas = [], [], []
    for doc in KB_DOCS:
        for i, chunk in enumerate(chunk_text(doc["text"])):
            ids.append(f"{doc['doc_id']}-c{i}")
            docs.append(chunk)
            metadatas.append({
                "doc_id": doc["doc_id"],
                "kind": doc["kind"],
                "service": doc["service"],
                "title": doc["title"],
                "chunk": i,
                # Seed KB docs are shared across orgs; org-owned docs
                # (a future feature) would carry their own org_id here.
                "org_id": "shared",
            })
    collection.add(ids=ids, documents=docs, metadatas=metadatas)
    return {"documents": len(KB_DOCS), "chunks": len(ids)}


def retrieve(query: str, n_results: int = 4,
             org_id: str | None = None) -> list[dict]:
    """Return the most relevant KB chunks as citation-ready dicts.

    Org scoping: when org_id is given, Chroma filters to chunks owned by
    that org plus the shared seed docs (org_id == "shared"). Without an
    org (legacy callers/tests) no filter is applied.
    """
    collection = get_collection()
    if collection.count() == 0:
        build_kb()
    where = {"org_id": {"$in": [org_id, "shared"]}} if org_id else None
    results = collection.query(query_texts=[query], n_results=n_results,
                               where=where)
    out = []
    for doc, meta, dist in zip(
        results["documents"][0], results["metadatas"][0], results["distances"][0]
    ):
        out.append({
            "doc_id": meta["doc_id"],
            "kind": meta["kind"],
            "title": meta["title"],
            "text": doc,
            "distance": round(float(dist), 4),
        })
    return out
