from pydantic import BaseModel, Field


class Provenance(BaseModel):
    level: str = Field("entry", description="'entry' = stored on the entry; 'inherited_from_entry' = chunk-level provenance inherited from its parent entry")
    url: str | None = None
    canonical_url: str | None = None
    domain: str | None = None
    filename: str | None = None
    import_key: str | None = None
    ingested_at: str | None = Field(None, description="Entry created_at (ISO-8601 text in the database)")
    updated_at: str | None = None
    content_fingerprint: str | None = Field(None, description="sha256 source fingerprint stored on the parts")
    fingerprint_current: bool | None = Field(None, description="True when stored part fingerprints match the current entry text")
    citation: dict | None = Field(None, description="Citation-ready metadata built only from stored fields")
    unavailable: list[str] = Field(
        default_factory=lambda: ["publication_date", "verification_date", "document_version", "source_authority", "passage_offsets"],
        description="Provenance fields that do not exist in the database and are therefore never returned",
    )


class EntryMetadata(BaseModel):
    category: str | None = None
    tags: list[str] = []
    priority: int
    is_active: bool
    parts: int | None = Field(None, description="Number of stored parts (chunks)")
    content_chars: int | None = None


class Entry(BaseModel):
    entry_id: str
    instance_id: str
    title: str
    type: str
    kind: str = Field(description="Derived kind; 'ticket_solution' for faq rows matching BridgeBot's Zendesk rule")
    data_class: str
    metadata: EntryMetadata | None = None
    content: str | None = None
    provenance: Provenance | None = None
    fields_included: list[str]


class ChunkMetadata(BaseModel):
    content_chars: int
    embed_model: str | None = None
    has_embedding: bool
    source_fingerprint: str | None = None
    category: str | None = None
    tags: list[str] = []
    priority: int
    is_active: bool


class Chunk(BaseModel):
    chunk_id: str
    entry_id: str
    instance_id: str
    part: int
    parts: int
    title: str
    type: str
    kind: str
    data_class: str
    metadata: ChunkMetadata | None = None
    content: str | None = None
    provenance: Provenance | None = None
    embedding: list[float] | None = Field(None, description="384-d VS-1 vector; only when include_embedding=true")
    fields_included: list[str]


class Reconstruction(BaseModel):
    entry_id: str
    title: str
    complete: bool = Field(description="True only when parts are contiguous 1..parts, all present and every part is a verbatim slice of the stored entry text")
    parts_expected: int | None
    parts_present: int
    missing_parts: list[int]
    all_parts_are_verbatim_slices: bool
    fingerprint_current: bool | None
    method: str = Field(description="'stored_entry_text' (the entry's full text is stored) – parts are verified against it")
    content: str | None
    content_chars: int
    reconstructed_from_parts_chars: int | None = Field(None, description="Length of the text rebuilt by de-overlapping consecutive parts")
    reconstructed_from_parts_matches: bool | None = None
    issues: list[str] = []


class BatchIds(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=100, examples=[["e4ac9b6a-f804-4023-a907-8adc88294fb1"]])
    fields: list[str] | None = Field(None, description="identifiers | metadata | content | provenance")
