"""Search the policy documents by keywords, by meaning (vectors), or both."""

from functools import cache

from rank_bm25 import BM25Okapi

from src.config import INDEX_DIR, POLICY_DIR, ROOT
from src.text import tokens

EMBEDDING_MODEL = "Xenova/multilingual-e5-small"  # small multilingual model, runs on the CPU
EMBEDDING_FILE = "onnx/model_quantized.onnx"


def load_chunks() -> list[dict]:
    """One chunk per '## ' section. The document title stays in the text to give context."""
    chunks = []
    for path in sorted(POLICY_DIR.glob("*.md")):
        title, *sections = path.read_text(encoding="utf-8").split("\n## ")
        title = title.removeprefix("# ").strip()
        for i, section in enumerate(sections):
            heading, body = section.split("\n", 1)
            chunks.append(
                {
                    "id": f"{path.stem}-{i}",
                    "doc": path.stem,
                    "title": title,
                    "text": f"{title} - {heading.strip()}: {body.strip()}",
                }
            )
    return chunks


@cache
def _embedder():
    from fastembed import TextEmbedding
    from fastembed.common.model_description import ModelSource, PoolingType

    TextEmbedding.add_custom_model(
        model=EMBEDDING_MODEL,
        pooling=PoolingType.MEAN,
        normalization=True,
        sources=ModelSource(hf=EMBEDDING_MODEL),
        dim=384,
        model_file=EMBEDDING_FILE,
    )
    return TextEmbedding(EMBEDDING_MODEL, cache_dir=str(ROOT / "models"))


def embed(texts: list[str], kind: str) -> list[list[float]]:
    """The E5 model expects a 'query: ' or 'passage: ' prefix."""
    return [v.tolist() for v in _embedder().embed([f"{kind}: {t}" for t in texts])]


class Retriever:
    def __init__(self, method: str = "vector"):  # best of the three, see reports/retrieval.json
        self.method = method
        self.chunks = load_chunks()
        self.by_id = {c["id"]: c for c in self.chunks}
        if method != "vector":
            self.bm25 = BM25Okapi([tokens(c["text"]) for c in self.chunks])
        if method != "keyword":
            _embedder()  # load now, so a missing model shows at startup and not in a customer's chat
            self.collection = self._build_index()

    def _build_index(self):
        import chromadb

        client = chromadb.PersistentClient(str(INDEX_DIR), chromadb.Settings(anonymized_telemetry=False))
        collection = client.get_or_create_collection("policies", metadata={"hnsw:space": "cosine"})
        texts = [c["text"] for c in self.chunks]
        saved = collection.get()
        if dict(zip(saved["ids"], saved["documents"], strict=True)) != {c["id"]: c["text"] for c in self.chunks}:
            if saved["ids"]:
                collection.delete(saved["ids"])
            collection.add(ids=[c["id"] for c in self.chunks], documents=texts, embeddings=embed(texts, "passage"))
        return collection

    def _keyword(self, query: str) -> list[str]:
        scores = self.bm25.get_scores(tokens(query))
        ranked = sorted(zip(scores, self.by_id, strict=True), key=lambda pair: -pair[0])
        return [chunk_id for score, chunk_id in ranked if score > 0]

    def _vector(self, query: str) -> list[str]:
        return self.collection.query(query_embeddings=embed([query], "query"), n_results=len(self.chunks))["ids"][0]

    def search(self, query: str, k: int = 4) -> list[dict]:
        if self.method == "keyword":
            ids = self._keyword(query)
        elif self.method == "vector":
            ids = self._vector(query)
        else:  # reciprocal rank fusion: a chunk ranked high in both lists wins
            scores: dict[str, float] = {}
            for ranking in (self._keyword(query), self._vector(query)):
                for rank, chunk_id in enumerate(ranking):
                    scores[chunk_id] = scores.get(chunk_id, 0) + 1 / (60 + rank)
            ids = sorted(scores, key=lambda chunk_id: -scores[chunk_id])
        return [self.by_id[i] for i in ids[:k]]


if __name__ == "__main__":
    Retriever()
    print("Policy index is ready")
