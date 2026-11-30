"""Pydantic schemas for VCE Smart Copilot (Multimodal AI Transaction & Query Assistant)."""
from typing import Annotated, Any, Dict, List, Literal, Optional
from pydantic import AfterValidator, BaseModel, BeforeValidator, Field, model_validator

from backend.schemas.person import PersonCreate


def _validate_integer_paise(value: Any) -> int:
    """Enforce strict integer-paise precision: reject floats, booleans, and decimal strings."""
    if isinstance(value, bool):
        raise ValueError("Monetary paise amount must be an integer, not a boolean.")
    if isinstance(value, float):
        raise ValueError("Monetary paise amount must be integer paise, not float.")
    if isinstance(value, str):
        stripped = value.strip()
        if "." in stripped:
            raise ValueError("Monetary paise amount must be integer paise, not a decimal string.")
        try:
            return int(stripped)
        except ValueError as exc:
            raise ValueError(f"Invalid integer paise value: {value!r}") from exc
    if isinstance(value, int):
        return value
    raise ValueError(f"Monetary paise amount must be an integer, got {type(value).__name__}.")


def _ensure_non_negative(value: int) -> int:
    if value < 0:
        raise ValueError("Monetary paise amount cannot be negative.")
    return value


NonNegativePaise = Annotated[int, BeforeValidator(_validate_integer_paise), AfterValidator(_ensure_non_negative)]


class AIWarning(BaseModel):
    code: str
    severity: Literal["error", "warning", "info"] = "warning"
    message: str
    field: Optional[str] = None
    existing_id: Optional[int] = None


class AICitizenCandidate(BaseModel):
    id: int
    name: str
    phone: Optional[str] = None
    village: Optional[str] = ""
    khata_no: Optional[str] = ""
    ration_card_no: Optional[str] = ""
    total_pending: NonNegativePaise = 0
    score: float = Field(default=1.0, ge=0.0, le=1.0)


class AICitizenMatch(BaseModel):
    match_type: Literal["existing", "new", "walk_in"] = "existing"
    person_id: Optional[int] = None
    existing_citizen: Optional[AICitizenCandidate] = None
    proposed_citizen: Optional[PersonCreate] = None
    candidates: List[AICitizenCandidate] = Field(default_factory=list)


class AIServiceMatch(BaseModel):
    service_id: Optional[str] = None
    name: str
    name_gu: Optional[str] = ""
    category: str = "General"
    portal: str = ""
    standard_fee: NonNegativePaise = 0
    portal_cost: NonNegativePaise = 0
    panchayat_share: NonNegativePaise = 0
    vce_commission: NonNegativePaise = 0


class AIPaymentSplit(BaseModel):
    total_amount: NonNegativePaise = 0
    received_amount: NonNegativePaise = 0
    udhar_amount: NonNegativePaise = 0
    payment_method: str = "Cash"
    transaction_reference: Optional[str] = None
    payment_date: Optional[str] = None
    payment_time: Optional[str] = None
    notes: Optional[str] = None

    @model_validator(mode="after")
    def validate_split_consistency(self) -> "AIPaymentSplit":
        if self.total_amount == 0 and (self.received_amount > 0 or self.udhar_amount > 0):
            self.total_amount = self.received_amount + self.udhar_amount
        elif self.total_amount > 0 and self.received_amount + self.udhar_amount != self.total_amount:
            # Reconcile udhar_amount automatically if received_amount <= total_amount
            if self.received_amount <= self.total_amount and self.udhar_amount == 0:
                self.udhar_amount = self.total_amount - self.received_amount
            else:
                raise ValueError(
                    f"received_amount ({self.received_amount}) + udhar_amount ({self.udhar_amount}) "
                    f"must equal total_amount ({self.total_amount}) in integer paise."
                )
        return self


class AIWorkDraft(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    description: Optional[str] = None
    category: str = "General"
    service_category: str = "General"
    service_name: str = ""
    portal_name: str = ""
    agreed_amount: NonNegativePaise = 0
    portal_cost: NonNegativePaise = 0
    panchayat_share: NonNegativePaise = 0
    vce_commission: NonNegativePaise = 0
    status: str = "Received"
    priority: str = "Medium"
    start_date: Optional[str] = None
    ack_no: Optional[str] = ""
    token_no: Optional[str] = ""
    notes: Optional[str] = None


class AIExpenseDraft(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    category_id: Optional[int] = None
    category_name: Optional[str] = None
    amount: NonNegativePaise
    payment_method: str = "Cash"
    expense_date: str
    expense_time: str = "12:00:00"
    vendor: Optional[str] = None
    receipt_ref: Optional[str] = None
    work_id: Optional[int] = None
    notes: Optional[str] = None


class AIWalletTopupDraft(BaseModel):
    wallet_id: Optional[int] = None
    portal_name: str = ""
    amount: NonNegativePaise
    payment_method: str = "UPI"
    reference_no: Optional[str] = None
    transaction_date: Optional[str] = None
    notes: Optional[str] = None


class AIDeptOrderDraft(BaseModel):
    order_id: Optional[int] = None
    dept_name: str = Field(..., min_length=1, max_length=150)
    scheme_name: str = Field(..., min_length=1, max_length=200)
    order_ref: Optional[str] = None
    target_units: int = Field(default=0, ge=0)
    completed_units: int = Field(default=0, ge=0)
    unit_rate: NonNegativePaise = 2000
    amount_received: NonNegativePaise = 0
    tds_deducted: NonNegativePaise = 0
    disallowed_amount: NonNegativePaise = 0
    claim_status: str = "In Progress"
    order_date: Optional[str] = None
    disbursement_date: Optional[str] = None
    notes: Optional[str] = None


class AIRemittanceDraft(BaseModel):
    amount: NonNegativePaise
    payment_method: str = "Cash"
    remittance_date: str
    talati_receipt_no: str = ""
    period_from: Optional[str] = None
    period_to: Optional[str] = None
    notes: Optional[str] = None


ActionTypeLiteral = Literal[
    "create_person",
    "create_work_and_payment",
    "create_work",
    "create_payment",
    "create_expense",
    "wallet_topup",
    "create_dept_order",
    "update_dept_order",
    "create_remittance",
]


class AIProposedAction(BaseModel):
    action_id: str
    action_type: ActionTypeLiteral
    label: str
    confirmed: bool = False
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)
    display_rupees: Optional[str] = None
    reasoning: Optional[str] = None
    citizen_match: Optional[AICitizenMatch] = None
    service_match: Optional[AIServiceMatch] = None
    work_draft: Optional[AIWorkDraft] = None
    payment_split: Optional[AIPaymentSplit] = None
    work_id: Optional[int] = None
    expense_draft: Optional[AIExpenseDraft] = None
    wallet_topup_draft: Optional[AIWalletTopupDraft] = None
    dept_order_draft: Optional[AIDeptOrderDraft] = None
    remittance_draft: Optional[AIRemittanceDraft] = None
    missing_fields: List[str] = Field(default_factory=list)
    warnings: List[AIWarning] = Field(default_factory=list)


class AIEntityReference(BaseModel):
    entity_type: Literal[
        "citizen",
        "work",
        "payment",
        "expense",
        "wallet",
        "dept_order",
        "remittance",
        "rojmel",
    ]
    id: Optional[int] = None
    label: str
    route: str
    subtitle: Optional[str] = None
    amount_formatted: Optional[str] = None


class AIQueryResult(BaseModel):
    answer: str
    entities: List[AIEntityReference] = Field(default_factory=list)
    highlights: Dict[str, str] = Field(default_factory=dict)
    tools_used: List[str] = Field(default_factory=list)


class AIParseResponse(BaseModel):
    mode_requested: Literal["entry", "query", "auto"]
    mode_resolved: Literal["entry", "query"]
    intent: Optional[str] = None
    confidence: float = Field(default=0.85, ge=0.0, le=1.0)
    summary: str
    extracted_text: Optional[str] = None
    actions: List[AIProposedAction] = Field(default_factory=list)
    query_result: Optional[AIQueryResult] = None
    warnings: List[AIWarning] = Field(default_factory=list)
    missing_fields: List[str] = Field(default_factory=list)
    clarification_questions: List[str] = Field(default_factory=list)
    provider: str = "gemini"


class AICommitRequest(BaseModel):
    confirm_commit: bool = False
    acknowledge_warnings: bool = False
    actions: List[AIProposedAction] = Field(..., min_length=1)


class AICommittedItem(BaseModel):
    action_id: str
    action_type: str
    person_id: Optional[int] = None
    person_created: bool = False
    work_id: Optional[int] = None
    token_no: Optional[str] = None
    payment_id: Optional[int] = None
    expense_id: Optional[int] = None
    wallet_id: Optional[int] = None
    dept_order_id: Optional[int] = None
    remittance_id: Optional[int] = None
    message: str


class AICommitResponse(BaseModel):
    success: bool
    committed_count: int
    items: List[AICommittedItem]
    warnings: List[AIWarning] = Field(default_factory=list)


class AIAskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)
    date_context: Optional[str] = None
