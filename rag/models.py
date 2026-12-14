from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Document(Input):
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=50000)


class Query(Input):
    question: str = Field(min_length=1, max_length=500)
    top_k: int = Field(default=4, ge=1, le=8)


class Receipt(BaseModel):
    document_id: UUID
    chunks: int


class Source(BaseModel):
    document_id: UUID
    title: str
    index: int
    text: str
    score: float


class Answer(BaseModel):
    answer: str
    sources: list[Source]
