import math
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.common import EntryFilters
from app.schemas.resources import Provenance


class Method(str, Enum):
    hybrid = "hybrid"
    bm25 = "bm25"
    semantic = "semantic"
    exact = "exact"
    phrase = "phrase"
    identifier = "identifier"
    code = "code"


class Profile(str, Enum):
    bridgebot = "bridgebot"
    deterministic = "deterministic"


class ExactMatch(str, Enum):
    substring = "substring"
    substring_ci = "substring_ci"
    equals = "equals"


class ExactField(str, Enum):
    content = "content"
    title = "title"
    url = "url"
    canonical_url = "canonical_url"
    entry_id = "entry_id"
    chunk_id = "chunk_id"
    import_key = "import_key"


class BaseSearch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    limit: int = Field(12, ge=1, le=50, description="Maximum results returned")
    instance_id: str | None = Field(None, description="Search only this workspace (it must be granted to the API key). "
                                                       "Defaults to every granted workspace, or to the ?instance_id= query parameter.")
    filters: EntryFilters | None = None
    fields: list[str] | None = Field(None, description="identifiers | metadata | content | provenance | scores (default: all)")
    profile: Profile = Field(Profile.bridgebot, description="bridgebot = existing ordering (no tie-breaker); deterministic = adds chunk id as final sort key")


class SearchRequest(BaseSearch):
    query: str = Field(min_length=1, max_length=1000, examples=["What is a DRep?"])
    method: Method = Method.hybrid
    candidates: int = Field(40, ge=1, le=100, description="Candidates per ranking (BridgeBot KB_SEARCH_CANDIDATES = 40)")
    min_similarity: float = Field(0.52, ge=-1, le=1, description="Cosine similarity floor for vector candidates (BridgeBot 0.52)")
    operator: str = Field("or", pattern="^(or|and)$", description="BM25 term combination: or (BridgeBot) | and (conjunction_mode)")
    fuzzy: bool = Field(False, description="BM25 only: fuzzy match on content with edit distance 1 (paradedb.match)")
    snippet: bool = Field(False, description="BM25 family: return paradedb.snippet (contains <b> tags; escape before rendering)")
    degrade: bool = Field(True, description="hybrid: fall back to BM25 only when the embedder is unavailable (BridgeBot behaviour)")
    exact_match: ExactMatch = ExactMatch.substring
    exact_field: ExactField = ExactField.content
    phrase_field: str = Field("content", pattern="^(content|title)$")
    slop: int = Field(0, ge=0, le=10, description="phrase: allowed token distance")

    @field_validator("query")
    @classmethod
    def _no_nul(cls, v):
        if "\x00" in v:
            raise ValueError("query must not contain NUL characters")
        return v


class TextSearch(BaseSearch):
    query: str = Field(min_length=1, max_length=1000)

    @field_validator("query")
    @classmethod
    def _no_nul(cls, v):
        if "\x00" in v:
            raise ValueError("query must not contain NUL characters")
        return v


class BM25Request(TextSearch):
    candidates: int = Field(40, ge=1, le=100)
    operator: str = Field("or", pattern="^(or|and)$")
    fuzzy: bool = False
    snippet: bool = False


class SemanticRequest(TextSearch):
    candidates: int = Field(40, ge=1, le=100)
    min_similarity: float = Field(0.52, ge=-1, le=1)


class HybridRequest(TextSearch):
    candidates: int = Field(40, ge=1, le=100)
    min_similarity: float = Field(0.52, ge=-1, le=1)
    snippet: bool = False
    degrade: bool = True


class ExactRequest(TextSearch):
    match: ExactMatch = ExactMatch.substring
    field: ExactField = ExactField.content


class PhraseRequest(TextSearch):
    field: str = Field("content", pattern="^(content|title)$")
    slop: int = Field(0, ge=0, le=10)
    snippet: bool = False


class CodeRequest(TextSearch):
    snippet: bool = False


class VectorRequest(BaseSearch):
    vector: list[float] = Field(min_length=1, max_length=4096, description="384 finite floats from vector space VS-1 (fastembed BAAI/bge-small-en-v1.5 ONNX-Q)")
    vector_space: str = Field("VS-1", description="Only 'VS-1' is supported")
    candidates: int = Field(40, ge=1, le=100)
    min_similarity: float = Field(0.52, ge=-1, le=1)

    @field_validator("vector")
    @classmethod
    def _finite(cls, v):
        if not all(math.isfinite(x) for x in v):
            raise ValueError("vector contains non-finite values")
        return v


class BatchSearchRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    searches: list[SearchRequest] = Field(min_length=1, max_length=10)


class Scores(BaseModel):
    hybrid: float | None = Field(None, description="rrf x (1 + 0.1 x priority); final hybrid ordering; NOT a probability")
    rrf: float | None = Field(None, description="Sum of 1/(60+rank) over the BM25 and vector rankings")
    bm25: float | None = Field(None, description="Tantivy BM25 score; unbounded, not comparable across queries")
    bm25_rank: int | None = None
    similarity: float | None = Field(None, description="Cosine similarity 1 - distance in VS-1")
    distance: float | None = Field(None, description="Cosine distance (<=>)")
    vector_rank: int | None = None


class SearchHit(BaseModel):
    rank: int
    search_method: str
    level: str = Field(description="'chunk' (part) or 'entry'")
    chunk_id: str | None = None
    entry_id: str
    instance_id: str
    part: int | None = None
    parts: int | None = None
    title: str
    type: str
    kind: str
    data_class: str
    category: str | None = None
    tags: list[str] | None = None
    priority: int | None = None
    is_active: bool | None = None
    content: str | None = None
    snippet: str | None = None
    scores: Scores | None = None
    provenance: Provenance | None = None
    embedding_model: str | None = None


class SearchMeta(BaseModel):
    model_config = ConfigDict(extra="allow")
    request_id: str | None = None
    took_ms: float | None = None
    api_version: str
    search_method: str
    profile: str
    bm25_query: str | None = None
    vector_space: str | None = None
    degraded: list[str] = []
    timings_ms: dict = {}
    notes: list[str] = []


class SearchResponse(BaseModel):
    data: list[SearchHit]
    meta: SearchMeta


class BatchSearchItem(BaseModel):
    index: int
    ok: bool
    result: SearchResponse | None = None
    error: dict | None = None


class BatchSearchResponse(BaseModel):
    data: list[BatchSearchItem]
    meta: dict
