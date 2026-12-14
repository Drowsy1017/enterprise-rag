from hashlib import sha256
from uuid import NAMESPACE_URL, UUID, uuid5

from .config import Settings
from .models import Answer, Document, Query, Receipt, Source
from .ollama import BackendError, Ollama
from .store import Store


def split(text: str, size: int, overlap: int) -> list[str]:
    chunks = []
    for start in range(0, len(text), size - overlap):
        part = text[start : start + size].strip()
        if part:
            chunks.append(part)
        if start + size >= len(text):
            break
    return chunks


class Service:
    def __init__(self, cfg: Settings, llm: Ollama, store: Store):
        self.cfg = cfg
        self.llm = llm
        self.store = store

    def ready(self):
        self.llm.check_models()
        self.store.ensure(len(self.llm.embed(["ready"])[0]), refresh=True)

    def ingest(self, tenant: str, document: Document) -> Receipt:
        chunks = split(document.text, self.cfg.chunk_size, self.cfg.overlap)
        digest = sha256(document.model_dump_json().encode()).hexdigest()
        doc_id = uuid5(NAMESPACE_URL, f"{tenant}/{digest}")
        vectors = []
        for i in range(0, len(chunks), 16):
            vectors.extend(self.llm.embed(chunks[i : i + 16]))
        if any(len(v) != len(vectors[0]) for v in vectors):
            raise BackendError()
        self.store.save(tenant, doc_id, document.title, chunks, vectors)
        return Receipt(document_id=doc_id, chunks=len(chunks))

    def search(self, tenant: str, q: Query) -> list[Source]:
        vector = self.llm.embed([q.question])[0]
        return self.store.search(tenant, vector, q.top_k, self.cfg.min_score)

    def ask(self, tenant: str, q: Query) -> Answer:
        sources = self.search(tenant, q)
        answer = self.llm.answer(q.question, sources) if sources else "查無足夠的相關資料。"
        return Answer(answer=answer, sources=sources)

    def delete(self, tenant: str, doc_id: UUID):
        self.store.delete(tenant, doc_id)
