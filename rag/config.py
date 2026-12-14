from typing import Annotated, Literal

from pydantic import BaseModel, Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Client(BaseModel):
    tenant: Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]{1,64}$")]
    key: SecretStr
    role: Literal["reader", "writer"] = "reader"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="RAG_", env_file=".env", extra="ignore")
    clients: list[Client] = Field(min_length=1)
    qdrant_url: str = "http://localhost:6333"
    qdrant_key: SecretStr | None = None
    ollama_url: str = "http://localhost:11434"
    embed_model: str = "bge-m3"
    chat_model: str = "qwen2.5:7b"
    collection: str = Field(default="knowledge_v1", pattern=r"^[A-Za-z0-9_-]{1,100}$")
    chunk_size: int = Field(default=600, ge=100, le=1000)
    overlap: int = Field(default=80, ge=0)
    min_score: float = Field(default=0.45, ge=-1, le=1)
    timeout: float = Field(default=120, gt=0, le=600)

    @model_validator(mode="after")
    def validate_settings(self):
        keys = [c.key.get_secret_value() for c in self.clients]
        if len(set(keys)) != len(keys) or any(
            len(k) < 32 or not k.isascii() or not k.isprintable() or " " in k for k in keys
        ):
            raise ValueError("Use unique API keys of at least 32 visible ASCII characters")
        if self.chunk_size - self.overlap < 100:
            raise ValueError("chunk_size minus overlap must be at least 100")
        return self
