"""Hybrid RAG on Qdrant: dense multilingual embeddings + sparse BM25-style vectors, fused with RRF.

* Dense:  sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 via fastembed (runs locally, free, Hindi+English)
* Sparse: our own tokenizer (works for Devanagari AND romanised Hinglish) -> term-frequency vectors;
          Qdrant applies IDF server-side (Modifier.IDF), giving BM25-like keyword matching.
* Fusion: Qdrant Query API, prefetch both, Reciprocal Rank Fusion.
* Store:  Qdrant local mode (a folder, no server) by default; set QDRANT_URL / QDRANT_API_KEY for Qdrant Cloud.

Why hybrid: Hinglish words ("neend", "kabhi kabhi") are rare tokens that keyword search nails, while
cross-lingual paraphrases ("what does several days mean" vs Hindi text) need semantic search.
"""
import hashlib
import logging
import re
import threading
import uuid
import zlib
from collections import Counter
from pathlib import Path

from qdrant_client import QdrantClient, models

from . import config, llm

log = logging.getLogger("mannsaathi.rag")

COLLECTION = "knowledge"
DENSE = "dense"
SPARSE = "sparse"
_TOKEN = re.compile(r"[^\s.,!?;:()\"'।|/\-*#\[\]{}<>=_`~]+")
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")


# ---------------------------------------------------------------- text utilities
# Function words carry no topic; in short Hinglish queries they otherwise decide ties ("ko", "ka", "hai").
STOPWORDS = set("""
a an the is are was were be been am i me my you your it its this that these those to of in on at for with and or
do does did can could will would should what how why when which who about from as by if not no so than then there
ko ka ki ke hai hain tha thi the kya kaise kyun kab main mai mujhe mera meri mere hum se me mein aur ho hota hoti
karu karun karna kar karo toh to bhi ye yeh wo woh ek koi kuch bahut liye par
का की के को है हैं था थी थे क्या कैसे क्यों मैं मुझे मेरा मेरी मेरे हम से में और हो होता होती कर करूँ करूं करना
तो भी यह ये वह वो एक कोई लिए पर ने
""".split())


def tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN.findall(text)]


def sparse_vector(text: str, k1: float = 1.2) -> models.SparseVector:
    """BM25 term-frequency part (saturated); IDF is applied by Qdrant."""
    toks = [t for t in tokenize(text) if t not in STOPWORDS] or tokenize(text)
    tf = Counter(zlib.crc32(t.encode("utf-8")) & 0x7FFFFFFF for t in toks)
    idx = list(tf)
    return models.SparseVector(indices=idx, values=[(f * (k1 + 1)) / (f + k1) for f in tf.values()])


def chunk_markdown(text: str, source: str) -> list[dict]:
    """One chunk per '## ' section; the document '# ' title is kept as context."""
    doc_title = next((ln[2:].strip() for ln in text.splitlines() if ln.startswith("# ")), source)
    chunks = []
    for part in re.split(r"\n(?=## )", text):
        part = part.strip()
        if not part.startswith("## "):
            continue
        heading, _, body = part.partition("\n")
        chunks.append({"source": source, "doc_title": doc_title, "section": heading[3:].strip(), "text": body.strip()})
    return chunks


def chunk_plain(text: str, source: str, size: int = 900, overlap: int = 150) -> list[dict]:
    """Paragraph-aware fixed-size chunking for PDFs / txt."""
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    chunks, buf = [], ""
    for p in paras:
        if len(buf) + len(p) > size and buf:
            chunks.append(buf)
            buf = buf[-overlap:]
        buf = (buf + "\n" + p).strip()
        while len(buf) > size * 1.5:  # one giant paragraph
            chunks.append(buf[:size])
            buf = buf[size - overlap:]
    if buf:
        chunks.append(buf)
    return [{"source": source, "doc_title": source, "section": f"part {i + 1}", "text": c} for i, c in enumerate(chunks)]


def extract_text(filename: str, data: bytes) -> tuple[str, bool]:
    """Return (text, is_markdown)."""
    name = filename.lower()
    if name.endswith(".pdf"):
        import io

        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        return "\n\n".join((page.extract_text() or "") for page in reader.pages), False
    text = data.decode("utf-8", errors="replace")
    return text, name.endswith(".md")


# ---------------------------------------------------------------- store
class KnowledgeBase:
    def __init__(self):
        self._lock = threading.Lock()
        self.client = (QdrantClient(url=config.QDRANT_URL, api_key=config.QDRANT_API_KEY or None)
                       if config.QDRANT_URL else QdrantClient(path=str(config.QDRANT_PATH)))
        self._embedder = None
        self.dense_ok = config.EMBED_MODEL.lower() not in ("", "none")  # EMBED_MODEL=none -> keyword-only
        self._ensure_collection()

    # dense model is loaded lazily (first use downloads ~220 MB once)
    def _embed(self, texts: list[str]) -> list[list[float]] | None:
        if not self.dense_ok:
            return None
        try:
            if self._embedder is None:
                from fastembed import TextEmbedding

                self._embedder = TextEmbedding(config.EMBED_MODEL)
            return [v.tolist() for v in self._embedder.embed(texts)]
        except Exception as exc:  # offline machine, no model cache, etc. -> keyword-only search
            log.warning("Dense embeddings unavailable, falling back to sparse only: %s", exc)
            self.dense_ok = False
            return None

    def _ensure_collection(self):
        if self.client.collection_exists(COLLECTION):
            return
        self.client.create_collection(
            COLLECTION,
            vectors_config={DENSE: models.VectorParams(size=config.EMBED_DIM, distance=models.Distance.COSINE)},
            sparse_vectors_config={SPARSE: models.SparseVectorParams(modifier=models.Modifier.IDF)},
        )

    # ---------------- write
    def add_document(self, source: str, text: str, markdown: bool, origin: str = "upload") -> int:
        chunks = chunk_markdown(text, source) if markdown else chunk_plain(text, source)
        chunks = [c for c in chunks if c["text"]]
        if not chunks:
            return 0
        digest = hashlib.sha1(text.encode("utf-8")).hexdigest()
        embed_texts = [f"{c['section']}\n{c['text']}" for c in chunks]
        dense = self._embed(embed_texts)
        points = []
        for i, c in enumerate(chunks):
            vec = {SPARSE: sparse_vector(f"{c['section']} {c['section']} {c['text']}")}  # heading weighted x2
            vec[DENSE] = dense[i] if dense else [0.0] * config.EMBED_DIM
            points.append(models.PointStruct(
                id=str(uuid.uuid5(uuid.NAMESPACE_URL, f"{source}#{i}")), vector=vec,
                payload={**c, "chunk": i, "hash": digest, "origin": origin,
                         "lang": "hi" if _DEVANAGARI.search(c["text"]) else "en"}))
        with self._lock:
            self.delete_document(source)
            self.client.upsert(COLLECTION, points=points)
        return len(points)

    def delete_document(self, source: str) -> None:
        self.client.delete(COLLECTION, points_selector=models.FilterSelector(filter=models.Filter(
            must=[models.FieldCondition(key="source", match=models.MatchValue(value=source))])))

    def documents(self) -> list[dict]:
        docs: dict[str, dict] = {}
        offset = None
        while True:
            pts, offset = self.client.scroll(COLLECTION, limit=256, offset=offset, with_payload=True, with_vectors=False)
            for p in pts:
                d = docs.setdefault(p.payload["source"], {"source": p.payload["source"], "title": p.payload["doc_title"],
                                                          "origin": p.payload.get("origin"), "chunks": 0,
                                                          "hash": p.payload.get("hash")})
                d["chunks"] += 1
            if offset is None:
                break
        return sorted(docs.values(), key=lambda d: d["source"])

    def sync_builtin(self, folder: Path) -> None:
        """Index knowledge/*.md, re-indexing only files whose content changed."""
        indexed = {d["source"]: d["hash"] for d in self.documents() if d["origin"] == "builtin"}
        for path in sorted(folder.glob("*.md")):
            text = path.read_text(encoding="utf-8")
            if indexed.get(path.name) != hashlib.sha1(text.encode("utf-8")).hexdigest():
                n = self.add_document(path.name, text, markdown=True, origin="builtin")
                log.info("Indexed %s (%d chunks)", path.name, n)

    # ---------------- read
    def search(self, query: str, k: int = 4, mode: str = "hybrid") -> list[dict]:
        sparse = sparse_vector(query)
        dense = self._embed([query]) if mode in ("hybrid", "dense") else None
        if mode == "dense" and not dense:
            return []
        if mode == "sparse" or not dense:
            res = self.client.query_points(COLLECTION, query=sparse, using=SPARSE, limit=k, with_payload=True)
        elif mode == "dense":
            res = self.client.query_points(COLLECTION, query=dense[0], using=DENSE, limit=k, with_payload=True)
        else:
            res = self.client.query_points(
                COLLECTION,
                prefetch=[models.Prefetch(query=dense[0], using=DENSE, limit=20),
                          models.Prefetch(query=sparse, using=SPARSE, limit=20)],
                query=models.FusionQuery(fusion=models.Fusion.RRF), limit=k, with_payload=True)
        return [{**p.payload, "score": round(p.score, 4), "id": str(p.id)} for p in res.points]


_kb: KnowledgeBase | None = None


_kb_lock = threading.Lock()


def kb() -> KnowledgeBase:
    """Process-wide singleton (Qdrant local mode allows one client per folder)."""
    global _kb
    with _kb_lock:
        if _kb is None:
            import atexit

            inst = KnowledgeBase()
            atexit.register(inst.client.close)
            inst.sync_builtin(config.KNOWLEDGE_DIR)
            _kb = inst
    return _kb


# ---------------------------------------------------------------- answer generation
FALLBACK = {
    "en": "I'm not sure about that. A doctor or counsellor can explain more. You can also call Tele-MANAS at 14416, free, 24x7.",
    "hi": "मुझे इसके बारे में पक्का नहीं पता। डॉक्टर या काउंसलर आपको बेहतर समझा सकते हैं। आप टेली-मानस 14416 पर मुफ़्त, 24x7 कॉल कर सकते हैं।",
}


def cite(hit: dict) -> str:
    return f"{hit['doc_title']} › {hit['section']}"


def format_context(hits: list[dict]) -> str:
    return "\n\n".join(f"[{i + 1}] ({cite(h)})\n{h['text']}" for i, h in enumerate(hits))


def _offline_answer(hit: dict, lang: str) -> str:
    lines = [ln.strip() for ln in hit["text"].split("\n") if ln.strip()]
    hindi = [ln for ln in lines if _DEVANAGARI.search(ln)]
    english = [ln for ln in lines if not _DEVANAGARI.search(ln)]
    chosen = (hindi if lang == "hi" else english) or lines
    return " ".join(chosen)[:600] + " [1]"


# Uploaded documents may be foreign (e.g. US NIMH brochures with "988"/"911"). Users are in India: any sentence with a
# foreign crisis number is replaced, in code, with the Indian one (prompt rules alone are not a guarantee).
_FOREIGN_HELPLINE = re.compile(r"(?<![\d,])(988|911)(?![\d,])|988lifeline|lifeline\.org|crisis text line", re.I)
_INDIA_HELPLINE = {
    "en": "In India, call Tele-MANAS at 14416 or 1-800-891-4416 (free, 24x7), or 112 in an emergency.",
    "hi": "भारत में टेली-मानस 14416 या 1-800-891-4416 (मुफ़्त, 24x7) पर कॉल करें, आपातकाल में 112।",
}


def localise_helplines(text: str, lang: str) -> str:
    if not _FOREIGN_HELPLINE.search(text):
        return text
    parts = re.split(r"(?<=[.!?।])\s+", text)
    kept = [x for x in parts if not _FOREIGN_HELPLINE.search(x)]
    cites = "".join(dict.fromkeys(re.findall(r"\[\d+\]", " ".join(p for p in parts if p not in kept))))
    return " ".join(kept + [_INDIA_HELPLINE[lang] + (" " + cites if cites else "")]).strip()


def answer(question: str, lang: str, k: int = 4) -> dict:
    """Returns {"answer", "sources", "contexts"}; answers cite sources as [n]."""
    hits = kb().search(question, k=k)
    if not hits:
        return {"answer": FALLBACK[lang], "sources": [], "contexts": []}
    reply = llm.grounded_answer(question, format_context(hits), lang)
    text = localise_helplines(reply or _offline_answer(hits[0], lang), lang)
    used = sorted({int(n) for n in re.findall(r"\[(\d+)\]", text) if 0 < int(n) <= len(hits)})
    # Only passages the answer actually cites are reported as sources; an uncited answer gets none (never a guess).
    return {"answer": text,
            "sources": [{"n": n, "title": cite(hits[n - 1]), "source": hits[n - 1]["source"]} for n in used],
            "cited": bool(used),
            "contexts": [h["text"] for h in hits]}
