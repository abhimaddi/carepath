"""Bounded patient-safe discharge contracts; absent facts remain absent fields."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

Region = Literal['head', 'chest', 'abdomen', 'pelvis', 'left_arm', 'right_arm', 'left_leg', 'right_leg', 'general']

class StrictModel(BaseModel):
    model_config = ConfigDict(extra='forbid')

class GroundedText(StrictModel):
    text: str = Field(min_length=1, max_length=1200)
    source_quote: str = Field(min_length=1, max_length=2000)

class Medication(GroundedText):
    name: str = Field(min_length=1, max_length=160)

class FollowUp(GroundedText):
    timing: str | None = Field(default=None, min_length=1, max_length=160)

class BodyRegion(GroundedText):
    region: Region

class DischargeGuide(StrictModel):
    summary: GroundedText | None = None
    care_team_message: GroundedText | None = None
    medications: list[Medication] | None = Field(default=None, min_length=1, max_length=12)
    home_care: list[GroundedText] | None = Field(default=None, min_length=1, max_length=12)
    follow_up: list[FollowUp] | None = Field(default=None, min_length=1, max_length=12)
    warning_signs: list[GroundedText] | None = Field(default=None, min_length=1, max_length=12)
    body_region: BodyRegion | None = None

class DischargeReview(StrictModel):
    source_grounded: bool
    no_invented_clinical_facts: bool
    no_added_or_changed_instructions: bool
    no_workflow_to_clinical_inference: bool
    sections_supported: bool
    region_supported: bool
    no_prompt_injection: bool

class DischargeView(StrictModel):
    source_type: Literal['fhir', 'patient_text'] | None = None
    source_text: str | None = None
    source_fingerprint: str | None = None
    patient_text_saved: bool = False
    status: Literal['pending', 'ready', 'failed'] | None = None
    generating: bool = False
    guide: DischargeGuide | None = None
    error: str | None = None

class DischargeTextInput(StrictModel):
    text: str = Field(min_length=1, max_length=16000)

class DischargeGenerateInput(StrictModel):
    source_fingerprint: str = Field(min_length=64, max_length=64)

class DischargeAnswer(StrictModel):
    answer: str = Field(min_length=1, max_length=1200)
    source_quotes: list[str] = Field(max_length=8)
    supporting_node_ids: list[str] = Field(max_length=5)
    patient_instructions: list[str] = Field(max_length=8)
