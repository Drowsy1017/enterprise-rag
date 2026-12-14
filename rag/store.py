from threading import Lock
from uuid import UUID, uuid5

from qdrant_client import QdrantClient
from qdrant_client import models as m
from qdrant_client.http.exceptions import UnexpectedResponse

from .models import Source
from .ollama import BackendError


def scope(tenant: str, document_id: UUID | None = None):
    fields = {"tenant": tenant}
    if document_id is not None:
        fields["document_id"] = str(document_id)
    return m.Filter(
        must=[m.FieldCondition(key=k, match=m.MatchValue(value=v)) for k, v in fields.items()]
    )


class Store:
    def __init__(self, db: QdrantClient, name: str):
        self.db = db
        self.name = name
        self.lock = Lock()
        self.size = None

    def ensure(self, size: int, refresh=False):
        with self.lock:
            if self.size is None or refresh:
                if not self.db.collection_exists(self.name):
                    try:
                        self.db.create_collection(
                            self.name,
                            vectors_config=m.VectorParams(size=size, distance=m.Distance.COSINE),
                        )
                    except UnexpectedResponse as err:
                        if err.status_code != 409:
                            raise
                info = self.db.get_collection(self.name)
                params = info.config.params.vectors
                if (
                    not isinstance(params, m.VectorParams)
                    or params.distance != m.Distance.COSINE
                    or params.size != size
                ):
                    raise BackendError()
                for field in ("tenant", "document_id"):
                    if field not in info.payload_schema:
                        self.db.create_payload_index(
                            self.name,
                            field,
                            m.KeywordIndexParams(type="keyword", is_tenant=True)
                            if field == "tenant"
                            else m.PayloadSchemaType.KEYWORD,
                            wait=True,
                        )
                self.size = size
            if size != self.size:
                raise BackendError()

    def save(self, tenant, doc_id, title, chunks, vectors):
        self.ensure(len(vectors[0]))
        points = [
            m.PointStruct(
                id=str(uuid5(doc_id, str(i))),
                vector=v,
                payload={
                    "tenant": tenant,
                    "document_id": str(doc_id),
                    "index": i,
                    "title": title,
                    "text": t,
                },
            )
            for i, (t, v) in enumerate(zip(chunks, vectors, strict=True))
        ]
        self.db.upsert(self.name, points=points, wait=True)

    def search(self, tenant, vector, k, threshold):
        self.ensure(len(vector))
        hits = self.db.query_points(
            self.name,
            query=vector,
            query_filter=scope(tenant),
            score_threshold=threshold,
            limit=k,
            with_payload=True,
        ).points
        return [
            Source.model_validate({**h.payload, "score": h.score})
            for h in hits
            if h.payload and h.payload.get("tenant") == tenant
        ]

    def delete(self, tenant, doc_id):
        if self.db.collection_exists(self.name):
            self.db.delete(
                self.name, points_selector=m.FilterSelector(filter=scope(tenant, doc_id)), wait=True
            )
