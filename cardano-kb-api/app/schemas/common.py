from datetime import datetime
from enum import Enum
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel, ConfigDict, Field

T = TypeVar("T")


class Page(BaseModel):
    limit: int
    returned: int
    next_cursor: str | None = Field(None, description="Opaque cursor; pass back as `cursor` to get the next page. null = last page.")


class Meta(BaseModel):
    model_config = ConfigDict(extra="allow")
    request_id: str | None = None
    took_ms: float | None = None
    api_version: str


class ListResponse(BaseModel, Generic[T]):
    data: list[T]
    page: Page
    meta: Meta


class ItemResponse(BaseModel, Generic[T]):
    data: T
    meta: Meta


class BatchResponse(BaseModel, Generic[T]):
    data: list[T]
    missing: list[str] = Field(description="Requested ids that do not exist or are not visible to this API key (indistinguishable by design).")
    meta: Meta


class Problem(BaseModel):
    type: str = Field(examples=["/errors/not-found"])
    title: str
    status: int
    detail: Any
    instance: str | None = None
    request_id: str | None = None


class Group(str, Enum):
    knowledge = "knowledge"
    ticket_solutions = "ticket_solutions"
    urls = "urls"
    documents = "documents"


class EntryFilters(BaseModel):
    """Metadata filters shared by listing, search, export and statistics. Filters only narrow the
    server-side grants of the API key; they never widen them."""

    model_config = ConfigDict(extra="forbid")
    types: list[Literal["faq", "tech_note", "url", "document"]] | None = Field(None, description="Stored `type`", max_length=10)
    kinds: list[Literal["faq", "tech_note", "url", "document", "ticket_solution"]] | None = Field(None, description="Derived kind", max_length=10)
    data_classes: list[Literal["public_web", "org_faq", "internal_tech_note", "uploaded_document", "customer_ticket_solution"]] | None = Field(
        None, description="Narrow to data classes (intersected with the key's grants)", max_length=10)
    categories: list[str] | None = Field(None, max_length=50)
    tags: list[str] | None = Field(None, description="Entries having ANY of these tags", max_length=50)
    domain: str | None = Field(None, max_length=255, description="Source domain (host of the stored url)")
    min_priority: int | None = Field(None, ge=0, le=10)
    max_priority: int | None = Field(None, ge=0, le=10)
    is_active: bool | None = None
    created_since: datetime | None = None
    created_until: datetime | None = None
    updated_since: datetime | None = None
    updated_until: datetime | None = None
    entry_ids: list[str] | None = Field(None, max_length=100, description="Restrict to these entry (document) ids")
    group: Group | None = Field(None, description="BridgeBot search group")
    title_contains: str | None = Field(None, max_length=300, description="Case-insensitive substring of the title")
    url: str | None = Field(None, max_length=2000, description="Exact stored url")
    canonical_url: str | None = Field(None, max_length=2000, description="Exact canonical url")
    import_key: str | None = Field(None, max_length=300)
