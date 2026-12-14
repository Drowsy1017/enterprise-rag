import logging
import time
from contextlib import asynccontextmanager
from hashlib import sha256
from pathlib import Path
from secrets import compare_digest
from typing import Annotated
from uuid import UUID, uuid4

import httpx
from fastapi import Depends, FastAPI, HTTPException, Request, Security
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.security import APIKeyHeader
from qdrant_client import QdrantClient
from qdrant_client.http.exceptions import ApiException

from .config import Client, Settings
from .models import Answer, Document, Query, Receipt, Source
from .ollama import BackendError, Ollama
from .service import Service
from .store import Store

log = logging.getLogger("uvicorn.error")
header = APIKeyHeader(name="X-API-Key", auto_error=False)


def create_app(settings: Settings | None = None, service: Service | None = None):
    @asynccontextmanager
    async def lifespan(app):
        cfg = settings or Settings()
        app.state.cfg = cfg
        if service is not None:
            app.state.service = service
            yield
            return
        db = QdrantClient(
            url=cfg.qdrant_url,
            api_key=cfg.qdrant_key.get_secret_value() if cfg.qdrant_key else None,
            timeout=30,
        )
        try:
            with httpx.Client(
                base_url=cfg.ollama_url, timeout=cfg.timeout, trust_env=False
            ) as http:
                fingerprint = sha256(
                    f"{cfg.embed_model}/{cfg.chunk_size}/{cfg.overlap}".encode()
                ).hexdigest()[:16]
                app.state.service = Service(
                    cfg, Ollama(cfg, http), Store(db, f"{cfg.collection}_{fingerprint}")
                )
                yield
        finally:
            db.close()

    app = FastAPI(title="企業知識庫", version="1.0.0", lifespan=lifespan)

    @app.middleware("http")
    async def audit(request: Request, call_next):
        rid = uuid4().hex
        start = time.monotonic()
        response = await call_next(request)
        response.headers["X-Request-ID"] = rid
        response.headers["Cache-Control"] = "no-store"
        log.info(
            "request=%s tenant=%s route=%s status=%d ms=%d",
            rid,
            getattr(request.state, "tenant", "-"),
            getattr(request.scope.get("route"), "name", "-"),
            response.status_code,
            (time.monotonic() - start) * 1000,
        )
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse(
            {"detail": "Invalid request", "fields": [e["loc"] for e in exc.errors()]}, 422
        )

    @app.exception_handler(BackendError)
    @app.exception_handler(ApiException)
    async def unavailable(request, exc):
        log.warning("backend_error=%s", type(exc).__name__)
        return JSONResponse({"detail": "Knowledge service unavailable"}, 503)

    def authenticate(request: Request, key: str | None = Security(header)) -> Client:
        match = None
        for client in request.app.state.cfg.clients:
            if compare_digest(client.key.get_secret_value().encode(), (key or "").encode()):
                match = client
        if match is None:
            raise HTTPException(401, "Invalid API key")
        request.state.tenant = match.tenant
        return match

    def writer(client: Annotated[Client, Depends(authenticate)]):
        if client.role != "writer":
            raise HTTPException(403, "Write permission required")
        return client

    @app.get("/", include_in_schema=False)
    def demo() -> FileResponse:
        return FileResponse(
            Path(__file__).with_name("demo.html"),
            headers={
                "Content-Security-Policy": "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
            },
        )

    @app.get("/health/live")
    def live():
        return {"status": "ok"}

    @app.get("/health/ready")
    def ready(client: Annotated[Client, Depends(authenticate)]):
        app.state.service.ready()
        return {"status": "ready"}

    @app.post("/v1/documents")
    def ingest(document: Document, client: Annotated[Client, Depends(writer)]) -> Receipt:
        return app.state.service.ingest(client.tenant, document)

    @app.delete("/v1/documents/{document_id}", status_code=204)
    def delete(document_id: UUID, client: Annotated[Client, Depends(writer)]):
        app.state.service.delete(client.tenant, document_id)

    @app.post("/v1/search")
    def search(query: Query, client: Annotated[Client, Depends(authenticate)]) -> list[Source]:
        return app.state.service.search(client.tenant, query)

    @app.post("/v1/ask")
    def ask(query: Query, client: Annotated[Client, Depends(authenticate)]) -> Answer:
        return app.state.service.ask(client.tenant, query)

    return app


app = create_app()
