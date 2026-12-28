from typing import Dict, List, Literal, Optional
from pydantic import BaseModel, Field, field_validator, model_validator

DocumentFileType = Literal["pdf", "docx", "txt"]
RequirementSourceType = Literal["manual", "document", "both", "clarification"]


class UploadedDocumentPayload(BaseModel):
    id: str = Field(..., min_length=1, max_length=64)
    filename: str = Field(..., min_length=1, max_length=255)
    file_type: DocumentFileType
    size_bytes: int = Field(..., ge=1, le=5 * 1024 * 1024)
    char_count: int = Field(..., ge=1)
    page_count: Optional[int] = Field(default=None, ge=1)
    extracted_text: str = Field(..., min_length=1, max_length=20000)


class DocumentExtractResponse(BaseModel):
    documents: List[UploadedDocumentPayload]


class AnalyzeRequest(BaseModel):
    project_request: str = Field(
        default="",
        max_length=25000,
        description="Original manually typed client project request text to analyze.",
    )
    documents: List[UploadedDocumentPayload] = Field(
        default_factory=list,
        max_length=5,
        description="Optional uploaded requirement documents whose extracted text will be combined cleanly.",
    )

    @model_validator(mode="after")
    def validate_request_or_documents(self) -> "AnalyzeRequest":
        cleaned = (self.project_request or "").strip()
        self.project_request = cleaned
        has_manual = len(cleaned) >= 5
        has_docs = any(len((d.extracted_text or "").strip()) >= 5 for d in self.documents)
        if not has_manual and not has_docs:
            if cleaned and len(cleaned) < 5:
                raise ValueError("Please enter at least 5 characters describing the project request or upload a document.")
            raise ValueError("Project request cannot be empty. Enter requirements or upload a document.")
        return self


class RequirementItem(BaseModel):
    id: str = Field(..., description="Unique identifier for the requirement card.")
    name: str = Field(..., description="Concise requirement title.")
    status: Literal["Confirmed", "Unclear", "Missing"]
    explanation: str = Field(
        ...,
        description="Why this requirement received its classification.",
    )
    evidence: Optional[str] = Field(
        default=None,
        description="Exact verbatim substring from the original request (required for Confirmed and Unclear; null for Missing).",
    )
    category: Optional[str] = Field(
        default=None,
        description="Domain category such as Scope, Feature, Deliverable, Timeline, Design, Technical, Budget.",
    )
    severity: Optional[Literal["Low", "Medium", "High"]] = Field(
        default=None,
        description="Impact severity (High, Medium, Low), populated for Unclear and Missing findings.",
    )
    suggested_action: Optional[str] = Field(
        default=None,
        description="Concise actionable next step to resolve or clarify this finding.",
    )
    source_type: RequirementSourceType = "manual"
    source_document: Optional[str] = None


class ProjectBrief(BaseModel):
    project_overview: str = Field(default="To be confirmed.")
    project_objectives: List[str] = Field(default_factory=lambda: ["To be confirmed."])
    functional_requirements: List[str] = Field(default_factory=lambda: ["To be confirmed."])
    confirmed_features: List[str] = Field(default_factory=lambda: ["To be confirmed."])
    deliverables: List[str] = Field(default_factory=lambda: ["To be confirmed."])
    technical_requirements: List[str] = Field(default_factory=lambda: ["To be confirmed."])
    constraints: List[str] = Field(default_factory=lambda: ["To be confirmed."])
    priorities: List[str] = Field(default_factory=lambda: ["To be confirmed."])
    timeline: str = Field(default="To be confirmed.")
    responsibilities: List[str] = Field(default_factory=lambda: ["To be confirmed."])


class DeliverableItem(BaseModel):
    id: str
    title: str
    completed: bool = False
    evidence: Optional[str] = None
    source_type: RequirementSourceType = "manual"
    source_document: Optional[str] = None


class ClarificationQuestion(BaseModel):
    id: str
    question: str
    priority: Literal["High", "Medium", "Low"]
    related_to: str = Field(
        ...,
        description="The unclear or missing requirement this question resolves.",
    )
    reason: str = Field(
        ...,
        description="Brief reason why clarifying this early prevents rework.",
    )


class ClarityFactor(BaseModel):
    dimension: str
    status: Literal["Clear", "Partial", "Unclear", "Missing"]
    score: int = Field(..., ge=0)
    max_score: int = Field(..., ge=1)
    detail: str


class ClarityScore(BaseModel):
    overall_score: int = Field(..., ge=0, le=100)
    grade: Literal["Ready", "Moderate", "Needs Clarification", "Critical Gaps"]
    clear_items_count: int = Field(..., ge=0)
    missing_items_count: int = Field(..., ge=0)
    factors: List[ClarityFactor] = Field(default_factory=list)
    recommendations: List[str] = Field(default_factory=list)


class ConflictItem(BaseModel):
    id: str
    title: str
    severity: Literal["Low", "Medium", "High"]
    supporting_evidence: List[str] = Field(default_factory=list)
    explanation: str
    suggested_question: str
    suggested_action: Optional[str] = Field(
        default=None,
        description="Recommended concrete resolution step for the conflicting requirements.",
    )


class MissingDependencyItem(BaseModel):
    id: str
    source_requirement: str
    potential_dependency: str
    category: str
    rationale: str
    is_confirmed: Literal[False] = False
    evidence: Optional[str] = None


class RiskBreakdownItem(BaseModel):
    dimension: Literal[
        "Timeline Risk",
        "Budget Risk",
        "Technical Complexity Risk",
        "Dependency Risk",
    ]
    level: Literal["Low", "Medium", "High"]
    summary: str


class IdentifiedRisk(BaseModel):
    id: str
    title: str
    severity: Literal["Low", "Medium", "High"]
    supporting_evidence: List[str] = Field(default_factory=list)
    explanation: str
    recommended_action: str


class ComplexityIndicators(BaseModel):
    scope_tier: Literal["Small", "Moderate", "Large"]
    platform_count: int = Field(..., ge=0)
    integration_count: int = Field(..., ge=0)
    missing_critical_count: int = Field(..., ge=0)
    potential_dependency_count: int = Field(..., ge=0)


class FeasibilityAnalysis(BaseModel):
    overall_risk: Literal["Low", "Medium", "High"]
    advisory_note: str
    timeline_risk: RiskBreakdownItem
    budget_risk: RiskBreakdownItem
    technical_complexity_risk: RiskBreakdownItem
    dependency_risk: RiskBreakdownItem
    complexity_indicators: ComplexityIndicators
    risks: List[IdentifiedRisk] = Field(default_factory=list)
    recommended_next_steps: List[str] = Field(default_factory=list)


class AcceptanceRiskSolution(BaseModel):
    id: str
    title: str
    severity: Literal["Low", "Medium", "High"]
    source: Literal[
        "Conflict",
        "Feasibility Risk",
        "Missing Gap",
        "Unclear Expectation",
        "Advisory Dependency",
    ]
    supporting_evidence: List[str] = Field(default_factory=list)
    why_it_matters: str
    actionable_solution: str


class AcceptanceRecommendation(BaseModel):
    decision: Literal["Ready to Accept", "Clarify First", "High Risk"]
    headline: str
    rationale: str
    advisory_note: str
    clarity_score_value: int = Field(..., ge=0, le=100)
    overall_feasibility_risk: Literal["Low", "Medium", "High"]
    conflict_count: int = Field(..., ge=0)
    top_risks: List[AcceptanceRiskSolution] = Field(default_factory=list)
    actionable_solutions: List[str] = Field(default_factory=list)


class AnalyzeResponse(BaseModel):
    original_request: str
    manual_request: Optional[str] = None
    uploaded_documents: List[UploadedDocumentPayload] = Field(default_factory=list)
    analysis_mode: Literal["llm", "rule_based_fallback"]
    provider_info: str
    notice: Optional[str] = None
    confirmed: List[RequirementItem]
    unclear: List[RequirementItem]
    missing: List[RequirementItem]
    project_brief: ProjectBrief
    deliverables: List[DeliverableItem]
    clarification_questions: List[ClarificationQuestion]
    clarity_score: Optional[ClarityScore] = None
    conflicts: List[ConflictItem] = Field(default_factory=list)
    missing_dependencies: List[MissingDependencyItem] = Field(default_factory=list)
    feasibility_analysis: Optional[FeasibilityAnalysis] = None
    acceptance_recommendation: Optional[AcceptanceRecommendation] = None


class ScopeCheckRequest(BaseModel):
    original_request: str = Field(
        ...,
        min_length=5,
        max_length=15000,
        description="Original client project request or saved baseline text.",
    )
    confirmed_scope: List[str] = Field(
        default_factory=list,
        description="List of existing confirmed requirements or deliverables.",
    )
    original_timeline: Optional[str] = Field(
        default="To be confirmed.",
        description="Baseline confirmed timeline if available.",
    )
    original_budget: Optional[str] = Field(
        default="To be confirmed.",
        description="Baseline confirmed budget constraint if available.",
    )
    follow_up_message: str = Field(
        ...,
        min_length=3,
        max_length=15000,
        description="New follow-up client message to evaluate for scope creep.",
    )

    @field_validator("original_request", "follow_up_message")
    @classmethod
    def validate_non_empty_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Text field cannot be empty.")
        return cleaned


class ScopeChangeItem(BaseModel):
    id: str
    description: str
    category: Literal[
        "New Feature",
        "Expanded Scope",
        "New Platform",
        "New Integration",
        "Additional Deliverable",
        "Timeline Change",
        "Budget Change",
        "Contradiction",
    ]
    severity: Literal["Low", "Medium", "High"]
    evidence: str = Field(
        ...,
        description="Exact verbatim substring from the new follow-up message.",
    )
    included_in_original_scope: bool = False
    explanation: str
    timeline_impact: str
    budget_impact: str
    recommended_action: str
    suggested_action: Optional[str] = Field(
        default=None,
        description="Unified suggested action aligned with recommended_action.",
    )


class ScopeCheckResponse(BaseModel):
    original_request: str
    follow_up_message: str
    analysis_mode: Literal["llm", "rule_based_fallback"]
    provider_info: str
    notice: Optional[str] = None
    scope_creep_detected: bool
    overall_creep_risk: Literal["None", "Low", "Medium", "High"]
    summary: str
    original_scope_items: List[str] = Field(default_factory=list)
    new_scope_items: List[str] = Field(default_factory=list)
    changes: List[ScopeChangeItem] = Field(default_factory=list)


NegotiationScenarioType = Literal[
    "unclear_requirements",
    "added_scope",
    "reduced_deadline",
    "additional_work",
]
NegotiationToneType = Literal["collaborative", "firm", "executive"]


class NegotiationEvidenceInput(BaseModel):
    name: str
    evidence: Optional[str] = None
    explanation: Optional[str] = None


class NegotiationScopeChangeInput(BaseModel):
    description: str
    category: str = "Expanded Scope"
    severity: Literal["Low", "Medium", "High"] = "Medium"
    evidence: Optional[str] = None
    timeline_impact: Optional[str] = None
    budget_impact: Optional[str] = None


class NegotiationRequest(BaseModel):
    original_request: str = Field(
        ...,
        min_length=5,
        max_length=15000,
        description="Original client project request text.",
    )
    scenario: Literal[
        "auto",
        "unclear_requirements",
        "added_scope",
        "reduced_deadline",
        "additional_work",
    ] = "auto"
    tone: NegotiationToneType = "collaborative"
    confirmed_scope: List[str] = Field(default_factory=list)
    unclear_items: List[NegotiationEvidenceInput] = Field(default_factory=list)
    missing_items: List[str] = Field(default_factory=list)
    clarification_questions: List[str] = Field(default_factory=list)
    conflicts: List[NegotiationEvidenceInput] = Field(default_factory=list)
    scope_changes: List[NegotiationScopeChangeInput] = Field(default_factory=list)
    follow_up_message: Optional[str] = Field(default=None, max_length=15000)
    original_timeline: Optional[str] = Field(default="To be confirmed.")
    original_budget: Optional[str] = Field(default="To be confirmed.")
    custom_notes: Optional[str] = Field(default=None, max_length=2000)

    @field_validator("original_request")
    @classmethod
    def validate_original_request(cls, value: str) -> str:
        cleaned = value.strip()
        if len(cleaned) < 5:
            raise ValueError("Original project request must be at least 5 characters.")
        return cleaned


class NegotiationDraft(BaseModel):
    id: str
    scenario: NegotiationScenarioType
    scenario_label: str
    tone: NegotiationToneType
    subject: str
    message: str
    key_points: List[str] = Field(default_factory=list)
    evidence_used: List[str] = Field(default_factory=list)
    questions_included: List[str] = Field(default_factory=list)
    advisory_note: str


class NegotiationResponse(BaseModel):
    analysis_mode: Literal["llm", "rule_based_fallback"]
    provider_info: str
    notice: Optional[str] = None
    recommended_scenario: NegotiationScenarioType
    available_scenarios: List[NegotiationScenarioType] = Field(default_factory=list)
    draft: NegotiationDraft


class ClientSubmissionRequest(BaseModel):
    project_request: str = Field(
        default="",
        max_length=25000,
        description="Client project request text to submit and analyze.",
    )
    documents: List[UploadedDocumentPayload] = Field(default_factory=list, max_length=5)
    client_name: Optional[str] = Field(default=None, max_length=120)
    project_title: Optional[str] = Field(default=None, max_length=160)

    @model_validator(mode="after")
    def validate_client_request(self) -> "ClientSubmissionRequest":
        cleaned = (self.project_request or "").strip()
        self.project_request = cleaned
        has_manual = len(cleaned) >= 5
        has_docs = any(len((d.extracted_text or "").strip()) >= 5 for d in self.documents)
        if not has_manual and not has_docs:
            raise ValueError("Please enter at least 5 characters or upload a requirement document.")
        return self


class CreatorSyncProjectRequest(BaseModel):
    project_request: str = Field(default="", max_length=120000)
    manual_request: Optional[str] = Field(default=None, max_length=25000)
    uploaded_documents: List[UploadedDocumentPayload] = Field(default_factory=list, max_length=5)
    client_name: Optional[str] = Field(default=None, max_length=120)
    project_title: Optional[str] = Field(default=None, max_length=160)
    existing_project_code: Optional[str] = Field(default=None, max_length=32)
    analysis: AnalyzeResponse
    baseline_analysis: Optional[AnalyzeResponse] = None
    initial_answers: List[Dict[str, str]] = Field(default_factory=list)


class ReconcileAnswerInput(BaseModel):
    question_id: str
    question: Optional[str] = None
    related_to: Optional[str] = None
    answer: str = ""
    answered_by: Literal["Client", "Creator"] = "Client"
    answered_at: Optional[str] = None


class ReconcileAnalysisRequest(BaseModel):
    baseline_analysis: AnalyzeResponse
    answers: List[ReconcileAnswerInput] = Field(default_factory=list)


class ConnectedAnswerInput(BaseModel):
    question_id: str = Field(..., min_length=1, max_length=64)
    answer: str = Field(default="", max_length=4000)


class SubmitAnswersRequest(BaseModel):
    responder: Literal["Client", "Creator"] = "Client"
    answers: List[ConnectedAnswerInput] = Field(..., min_length=1, max_length=50)


class ConnectedAnswerRecord(BaseModel):
    question_id: str
    question: str
    related_to: str
    answer: str
    answered_by: Literal["Client", "Creator"] = "Client"
    answered_at: str
    status: Literal["Answered", "Pending"] = "Answered"


class ConnectedProjectSummary(BaseModel):
    project_code: str
    project_title: str
    client_name: Optional[str] = None
    original_request: str
    submitted_by: Literal["Client", "Creator"] = "Client"
    status: str
    answered_count: int = 0
    total_questions: int = 0
    document_count: int = 0
    decision: Optional[Literal["Ready to Accept", "Clarify First", "High Risk"]] = None
    clarity_score: Optional[int] = None
    created_at: str
    updated_at: str


class ConnectedProjectDetail(BaseModel):
    project_code: str
    project_title: str
    client_name: Optional[str] = None
    original_request: str
    manual_request: Optional[str] = None
    uploaded_documents: List[UploadedDocumentPayload] = Field(default_factory=list)
    submitted_by: Literal["Client", "Creator"] = "Client"
    status: str
    analysis: AnalyzeResponse
    baseline_analysis: Optional[AnalyzeResponse] = None
    answers: Dict[str, ConnectedAnswerRecord] = Field(default_factory=dict)
    created_at: str
    updated_at: str


