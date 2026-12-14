import json
from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from qdrant_client import QdrantClient

from rag.config import Settings
from rag.main import create_app
from rag.models import Query
from rag.ollama import BackendError, Ollama
from rag.service import Service, split
from rag.store import Store

clients = [
    {"tenant": t, "key": k * 32, "role": r}
    for t, k, r in [("a", "a", "writer"), ("a", "r", "reader"), ("b", "b", "writer")]
]
doc = {"title": "員工手冊", "text": "每週五可遠端工作。"}
question = {"question": "何時可遠端工作？"}


def auth(k):
    return {"X-API-Key": k * 32}


@pytest.fixture
def cfg():
    return Settings(_env_file=None, clients=clients, min_score=0.45, chunk_size=600, overlap=80)


@pytest.mark.parametrize(
    "value,expected",
    [("abc", ["abc"]), ("abcde", ["abc", "cde"]), ("abcdef", ["abc", "cde", "ef"]), ("", [])],
)
def test_split(value, expected):
    assert split(value, 3, 1) == expected


@pytest.mark.parametrize(
    "bad",
    [
        {"clients": clients * 2},
        {"overlap": 599, "chunk_size": 600},
        {"clients": [{"tenant": "a", "key": "short"}]},
    ],
)
def test_settings(bad):
    with pytest.raises(ValidationError):
        Settings(_env_file=None, **{"clients": clients, **bad})


def test_no_evidence(cfg):
    llm, store = Mock(), Mock()
    llm.embed.return_value = [[1.0]]
    store.search.return_value = []
    result = Service(cfg, llm, store).ask("a", Query(**question))
    assert not result.sources
    llm.answer.assert_not_called()


@pytest.mark.parametrize("vectors", [None, [], [[0, 0]], [[1, "bad"]], [[1], [2]]])
def test_invalid_embedding(cfg, vectors):
    http = Mock()
    http.post.return_value.json.return_value = {"embeddings": vectors}
    with pytest.raises(BackendError):
        Ollama(cfg, http).embed(["item"])


@pytest.fixture
def api(cfg):
    def respond(req):
        body = json.loads(req.content)
        if req.url.path == "/api/show":
            return httpx.Response(200, json={})
        if req.url.path == "/api/embed":
            if body["input"] == ["fail"]:
                return httpx.Response(500, text="sensitive error")
            return httpx.Response(
                200,
                json={
                    "embeddings": [
                        [0.0, 1.0] if t == "other" else [1.0, 0.0] for t in body["input"]
                    ]
                },
            )
        assert req.url.path == "/api/chat"
        assert json.loads(body["messages"][1]["content"])["evidence"] == [dict(id=1, **doc)]
        return httpx.Response(200, json={"message": {"content": "週五 [1]"}})

    db = QdrantClient(":memory:")
    with httpx.Client(base_url="http://test", transport=httpx.MockTransport(respond)) as http:
        service = Service(cfg, Ollama(cfg, http), Store(db, "test"))
        with TestClient(create_app(cfg, service)) as client:
            yield client
    db.close()


def test_lifecycle(api):
    assert api.get("/health/live").status_code == 200
    assert api.get("/health/ready", headers=auth("a")).status_code == 200

    def write(k):
        return api.post("/v1/documents", headers=auth(k), json=doc).json()["document_id"]

    first = write("a")
    assert write("a") == first
    assert api.post("/v1/search", headers=auth("b"), json=question).json() == []
    other = write("b")
    assert first != other
    path = f"/v1/documents/{first}"
    assert api.delete(path, headers=auth("b")).status_code == 204
    result = api.post("/v1/ask", headers=auth("r"), json=question)
    assert result.headers["X-Request-ID"]
    assert result.json()["answer"] == "週五 [1]"
    assert [s["document_id"] for s in result.json()["sources"]] == [first]
    assert api.post("/v1/search", headers=auth("r"), json={"question": "other"}).json() == []
    assert api.delete(path, headers=auth("a")).status_code == 204
    assert api.post("/v1/search", headers=auth("r"), json=question).json() == []
    assert (
        api.post("/v1/search", headers=auth("b"), json=question).json()[0]["document_id"] == other
    )


def test_permissions(api):
    for key, code in [("", 401), ("x", 401), ("r", 403)]:
        assert api.post("/v1/documents", headers=auth(key), json=doc).status_code == code
    for extra in [{"tenant": "b"}, {"top_k": 9}, {"question": "  "}]:
        assert (
            api.post("/v1/search", headers=auth("r"), json={**question, **extra}).status_code == 422
        )


def test_failure(api):
    r = api.post("/v1/ask", headers=auth("r"), json={"question": "fail"})
    assert r.status_code == 503 and "sensitive" not in r.text


def test_batch_failure_prevents_partial_write(cfg):
    from rag.models import Document

    llm, store = Mock(), Mock()
    llm.embed.side_effect = [[[1.0]] * 16, BackendError()]
    with pytest.raises(BackendError):
        Service(cfg, llm, store).ingest("a", Document(title="large", text="x" * 9000))
    assert llm.embed.call_count == 2
    store.save.assert_not_called()


def test_incompatible_collection():
    db = QdrantClient(":memory:")
    try:
        Store(db, "existing").ensure(3)
        with pytest.raises(BackendError):
            Store(db, "existing").ensure(4)
    finally:
        db.close()


def test_demo_does_not_embed_credentials(api):
    page = api.get("/")
    assert page.status_code == 200
    assert "text/html" in page.headers["content-type"]
    assert "知識庫問答" in page.text
    assert all(c["key"] not in page.text for c in clients)
    assert api.post("/v1/ask", json=question).status_code == 401


def test_openapi(api):
    schema = api.get("/openapi.json").json()
    assert schema["paths"]["/v1/ask"]["post"]["security"]
    assert schema["components"]["securitySchemes"]["APIKeyHeader"]["name"] == "X-API-Key"


def test_citation_only_returns_labelled_excerpt(cfg):
    http = Mock()
    http.post.return_value.json.return_value = {"message": {"content": "[1]"}}
    answer = Ollama(cfg, http).answer("何時？", [Mock(title="手冊", text="週五")])
    assert "原文" in answer and "週五" in answer
