from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator


Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]
Key = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Kind = Literal['industry_segment', 'product_technology', 'organization', 'commodity',
               'financial_asset', 'economic_variable']
IDENTITY_FIELDS = {
    'industry_segment': {'definition', 'scope'},
    'product_technology': {'definition', 'scope'},
    'organization': {'registry', 'registry_id', 'jurisdiction'},
    'commodity': {'material', 'grade', 'market'},
    'financial_asset': {'market', 'instrument_type', 'instrument_code', 'currency'},
    'economic_variable': {'publisher', 'series_code', 'geography', 'tenor', 'unit'},
}


class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class EvidenceReference(StrictModel):
    source_kind: Literal['domain_config', 'registry', 'public_document', 'user_confirmation']
    source_ref: Text
    statement: Text


class ObjectDraft(StrictModel):
    kind: Kind
    name: Text
    definition: Text
    identity: dict[Key, Text]
    aliases: list[Text] = Field(default_factory=list, max_length=200)
    evidence: list[EvidenceReference] = Field(min_length=1, max_length=100)

    @model_validator(mode='after')
    def defined_identity(self):
        if set(self.identity) != IDENTITY_FIELDS[self.kind]:
            raise ValueError('identity_fields_must_match_object_kind')
        return self


class ResearchProfile(StrictModel):
    role: Text
    focus: list[Text] = Field(min_length=1, max_length=100)
    notes: str = Field(default='', max_length=8000)


class BindingDraft(StrictModel):
    domain_id: Key
    node_id: Key
    object_id: Key
    research_profile: ResearchProfile
    reason: Text
    evidence: list[EvidenceReference] = Field(min_length=1, max_length=100)
