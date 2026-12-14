"""Local setup and end-to-end verification."""

import argparse
import json
import secrets
import subprocess
from pathlib import Path
from uuid import uuid4


def init():
    path = Path(".env")
    if path.exists():
        print("Keeping existing .env")
        return
    clients = [{"tenant": "demo", "role": "writer", "key": secrets.token_hex(32)}]
    with path.open("x", encoding="utf8") as f:
        f.write("RAG_CLIENTS='" + json.dumps(clients) + "'\nRAG_CHAT_MODEL=qwen2.5:1.5b\n")


def smoke(cfg):
    import httpx

    key = next(c.key.get_secret_value() for c in cfg.clients if c.role == "writer")
    with httpx.Client(
        base_url="http://127.0.0.1:8080", headers={"X-API-Key": key}, timeout=300, trust_env=False
    ) as api:
        api.get("/health/ready").raise_for_status()
        marker = uuid4().hex
        text = f"測試專案 {marker} 的識別色是天藍色。"
        doc = (
            api.post("/v1/documents", json={"title": marker, "text": text})
            .raise_for_status()
            .json()
        )
        try:
            q = {"question": f"測試專案 {marker} 的識別色是什麼？"}
            for endpoint in ("search", "ask"):
                result = api.post("/v1/" + endpoint, json=q).raise_for_status().json()
                sources = result if endpoint == "search" else result["sources"]
                if not any(s["document_id"] == doc["document_id"] for s in sources):
                    raise RuntimeError("Missing test document")
            if "天藍" not in result["answer"] and "天蓝" not in result["answer"]:
                raise RuntimeError("Expected sky blue in answer")
        finally:
            api.delete("/v1/documents/" + doc["document_id"]).raise_for_status()
        hits = api.post("/v1/search", json=q).raise_for_status().json()
        if any(s["document_id"] == doc["document_id"] for s in hits):
            raise RuntimeError("Document still present")
        print("Ready, ingestion, search, generation and deletion passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["init", "pull", "smoke"])
    action = parser.parse_args().action
    if action == "init":
        init()
    else:
        from rag.config import Settings

        settings = Settings()
        if action == "pull":
            for model in (settings.embed_model, settings.chat_model):
                subprocess.run(
                    ["docker", "compose", "exec", "-T", "ollama", "ollama", "pull", model],
                    check=True,
                )
        else:
            smoke(settings)
