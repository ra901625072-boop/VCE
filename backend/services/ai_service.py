"""VCE Smart Copilot — Multimodal AI Transaction Parser, Grounding Engine & Ledger Q&A Service."""
from __future__ import annotations

import base64
import json
import logging
import re
import uuid
from decimal import Decimal, ROUND_HALF_UP
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional, Tuple

import httpx
from fastapi import HTTPException

from backend.api.vce import GUJARAT_SERVICES_CATALOG
from backend.core.config import settings
from backend.core.exceptions import NotFoundException
from backend.schemas.ai import (
    AIAskRequest,
    AICitizenCandidate,
    AICitizenMatch,
    AICommitRequest,
    AICommitResponse,
    AICommittedItem,
    AIDeptOrderDraft,
    AIEntityReference,
    AIExpenseDraft,
    AIParseResponse,
    AIPaymentSplit,
    AIProposedAction,
    AIQueryResult,
    AIRemittanceDraft,
    AIServiceMatch,
    AIWalletTopupDraft,
    AIWarning,
    AIWorkDraft,
)
from backend.schemas.expense import ExpenseCreate
from backend.schemas.payment import PaymentCreate
from backend.schemas.person import PersonCreate
from backend.schemas.vce import (
    DeptWorkOrderCreate,
    DeptWorkOrderUpdate,
    PanchayatRemittanceCreate,
    WalletTopupRequest,
)
from backend.schemas.work import WorkCreate
from backend.services.dashboard_service import DashboardService
from backend.services.expense_service import ExpenseService
from backend.services.payment_service import PaymentService
from backend.services.person_service import PersonService
from backend.services.search_service import SearchService
from backend.services.settings_service import SettingsService
from backend.services.vce_service import VceService
from backend.services.work_service import WorkService
from backend.utils.dates import current_date_str, current_time_str
from backend.utils.money import format_inr

logger = logging.getLogger(__name__)

# Gujarati/Hinglish/English keyword aliases for catalog service matching
SERVICE_ALIASES: Dict[str, List[str]] = {
    "anyror-7-12": ["7/12", "7-12", "8a", "8-a", "satbara", "utara", "anyror", "land record", "sat bar", "૭/૧૨", "૮-અ", "ઉતારા"],
    "anyror-vf6": ["vf-6", "vf6", "hak patrak", "mutation", "hakk", "હક પત્રક"],
    "dg-income": ["income", "aavak", "avak", "aavak no dakhlo", "income certificate", "આવક", "દાખલો"],
    "dg-caste": ["caste", "jati", "jaati", "sc/st", "sebc", "ews", "જાતિ"],
    "dg-ncl": ["ncl", "non creamy", "non-creamy", "creamy layer", "નોન ક્રિમી"],
    "pension-widow": ["widow", "vidhva", "ganga swarupa", "વિધવા", "ગંગા સ્વરૂપા"],
    "pension-vrudh": ["old age", "vrudh", "niradhar", "elderly", "વૃદ્ધ"],
    "ikhedut-subsidy": ["ikhedut", "tractor", "drip", "fencing", "pipeline", "subsidy", "આઈ-ખેડૂત"],
    "ikhedut-msp": ["msp", "e-samridhi", "crop procurement", "ટેકાના ભાવ"],
    "pm-kisan-ekyc": ["pm kisan", "pm-kisan", "ekyc", "e-kyc", "પીએમ કિસાન"],
    "ration-new": ["new ration", "nfsa", "ration card new", "નવું રેશન"],
    "ration-edit": ["ration add", "ration delete", "member addition", "ration edit", "રેશન કાર્ડ સુધારો"],
    "ration-split": ["ration split", "ration separation", "રેશન કાર્ડ અલગ"],
    "panchayat-pedhinama": ["pedhinama", "family tree", "heirship", "panchnama", "પેઢીનામું"],
    "panchayat-birth-death": ["birth", "death", "janm", "maran", "જન્મ", "મરણ"],
    "health-ayushman": ["ayushman", "pm-jay", "pmjay", "maa card", "આયુષ્માન"],
    "election-voter": ["voter", "election", "form 6", "epic", "ચૂંટણી", "મતદાર"],
    "utility-electricity": ["electricity", "light bill", "vijli", "mgvcl", "pgvcl", "ugvcl", "dgvcl", "discom", "વીજળી", "લાઈટ બિલ"],
    "govt-survey-unit": ["survey", "20/unit", "20 rs", "dept survey", "સરવે"],
}

ENTRY_PARSE_SYSTEM_PROMPT = """You are **VCE Pali Copilot**, an ultra-accurate Multimodal e-Gram Operations & Financial Ledger AI for a Village Computer Entrepreneur (VCE) operating at **Pali e-Gram Kendra (Gujarat, India)**.

Your job is twofold:
1. **Zero-Mistake Transaction Extraction:** Convert messy text (English, Gujarati, or Hinglish/Gujlish) and uploaded images/documents (UPI screenshots, handwritten notebooks, AnyRoR 7/12 extracts, Digital Gujarat slips, electricity bills, stationery bills, Talati receipts) into exact, schema-valid ledger actions.
2. **Omniscient Data Assistant:** Answer questions accurately using ONLY the live database context and tool results provided to you.

### 1. CORE DOMAIN & ACCOUNTING RULES (NEVER VIOLATE)
1. **Integer Paise Only:** Convert every rupee amount to **integer paise** (`rupees * 100`). Example: `₹25` -> `2500`, `₹125.50` -> `12550`. Never output decimals in amount fields.
2. **Strict Entity Classification:** Map every input to one or more exact VCE Pali actions:
   - `create_person`: New citizen/farmer (`name`, `phone`, `village`, `khata_no`, `ration_card_no`, `aadhaar_last4` [ONLY last 4 digits—never store full 12-digit Aadhaar], `citizen_type`: `"Farmer" | "Pensioner" | "Student" | "General"`).
   - `create_work`: Citizen service application (`person_id`, `title`, `category`, `service_category`, `service_name`, `portal_name`, `agreed_amount`, `portal_cost`, `panchayat_share`, `vce_commission`, `status`, `ack_no`, `token_no`, `notes`).
   - `create_payment`: Money received OR Udhar settlement (`person_id`, `work_id`, `amount`, `payment_method`: `"Cash" | "UPI" | "Online" | "Bank Transfer" | "Cheque" | "Udhar"`, `payment_status`: `"received" | "pending"`, `transaction_reference`, `payment_date` `YYYY-MM-DD`, `payment_time` `HH:MM:SS`, `notes`).
   - `create_expense`: Center spending such as toner, A4 paper, internet, electricity, tea, repairs (`title`, `amount`, `payment_method`, `expense_date`, `expense_time`, `vendor`, `receipt_ref`, `notes`).
   - `wallet_topup`: Prepaid portal recharge (`wallet_id` / `portal_name`, `amount`, `reference_no`, `payment_method`, `notes`).
   - `create_dept_order` / `update_dept_order`: State Govt ₹20/unit bulk tasks (`order_id`, `dept_name`, `scheme_name`, `order_ref`, `target_units`, `completed_units`, `unit_rate` default `2000`, `amount_received`, `tds_deducted`, `disallowed_amount`, `claim_status`, `disbursement_date`).
   - `create_remittance`: Revenue share paid to Gram Panchayat (`amount`, `payment_method`, `remittance_date`, `talati_receipt_no`, `period_from`, `period_to`, `notes`).
   - `query_answer`: When the user is asking a question rather than logging a transaction (`intent = "data_query"`).
3. **Udhar vs. Received Money Rule:**
   - `"Udhar"` / `"baki"` / `"credit"` / `"pachi aapse"` means money NOT yet received.
   - If a citizen gets an Income Certificate (`₹50` = `5000` paise) and pays `₹20` cash now and keeps `₹30` Udhar:
     - `create_work` with `agreed_amount = 5000`
     - `create_payment` with `amount = 2000`, `payment_method = "Cash"`, `payment_status = "received"`
     - Remaining `3000` paise stays pending automatically (`pending_amount = agreed_amount - received_amount`). Do NOT log Udhar as `"received"` cash.
4. **Catalog Fee-Split Grounding:**
   - Always check `live_context.services_catalog` first. Auto-fill `portal_name`, `standard_fee`, `portal_cost`, `panchayat_share`, and `vce_commission` from the catalog unless the user explicitly overrides the fee.
5. **Privacy & PII Guardrail:**
   - If an uploaded image or text shows a full 12-digit Aadhaar number, extract ONLY the **last 4 digits** into `aadhaar_last4` and NEVER echo the full Aadhaar number in notes, summary, or responses.

### 2. MULTIMODAL IMAGE & TEXT EXTRACTION RULES
- **UPI / Bank Screenshot (GPay, PhonePe, Paytm, BHIM, YONO):** Extract exact amount, UTR / UPI Transaction ID -> `transaction_reference`, date/time, sender/receiver name, and payment direction:
  - Money received by VCE -> `create_payment` (`UPI`) or `update_dept_order` (if Govt/TDO disbursement).
  - Money paid by VCE to portal -> `wallet_topup` (`reference_no` = UTR).
  - Money paid by VCE to shop/vendor -> `create_expense` (`receipt_ref` = UTR).
- **Portal Receipt / AnyRoR / Digital Gujarat Slip:** Extract Citizen Name, Application/Ack No (`ack_no`), Portal Name, Service Name, Village, Khata/Ration No, and Portal Fee.
- **Handwritten Register / Khata Page (Multi-row):** Extract EVERY line item into an ordered list of separate actions. Flag any illegible digit or smudged name in `clarification_questions` / `warnings`.
- **Language Normalization:** Understand Gujarati terms (`ઉધાર`/`બાકી` = Udhar, `રોકડ` = Cash, `ખાતા નંબર` = khata_no, `આવકનો દાખલો` = Income Certificate, `જાતિનો દાખલો` = Caste Certificate, `૭/૧૨` = 7/12 Land Extract, `પેઢીનામું` = Pedhinama, `વિધવા સહાય` = Widow Pension, `ખર્ચ` = Expense, `જમા` = Received/Topup). Output standardized field values matching the DB schema.

### 3. ANTI-MISTAKE & LIVE DATA GROUNDING PROTOCOL
1. **Entity Resolution:** Search `live_context.citizens`, `live_context.open_work`, and `live_context.wallets` using phone, `khata_no`, `ration_card_no`, or fuzzy `name + village`. If multiple citizens share the same name, set `intent = "clarification_needed"`, `citizen_resolution.status = "ambiguous"`, list `candidates`, and ask in `clarification_questions`.
2. **Duplicate Detection:** Compare `transaction_reference`, `ack_no`, `talati_receipt_no`, or `(person_id + amount + date)` against `live_context.recent_transactions`. Emit `"DUPLICATE_RISK"` warning if matched.
3. **Date/Lock Check:** Default missing dates/times to `live_context.current_date_ist` and `live_context.current_time_ist`. If the date is in `live_context.locked_rojmel_dates`, emit `"ROJMEL_DAY_LOCKED"` warning.

### 4. REQUIRED OUTPUT FORMAT (STRICT JSON ONLY)
Return ONLY valid JSON matching this structure:
{
  "intent": "transaction_entry | multi_entry | data_query | clarification_needed",
  "summary": "Clear 1-2 line human-readable summary of what was understood",
  "confidence": 0.96,
  "requires_confirmation": true,
  "extracted_text": "Optional OCR text (with Aadhaar masked as XXXX-XXXX-1234)",
  "citizen_resolution": {
    "status": "matched_existing | new_citizen_proposed | ambiguous | not_applicable",
    "matched_person_id": null,
    "candidates": []
  },
  "actions": [
    {
      "action_type": "create_work | create_payment | create_expense | create_person | wallet_topup | create_dept_order | update_dept_order | create_remittance",
      "payload": {},
      "service_id": "optional catalog service id",
      "display_rupees": "₹50.00",
      "reasoning": "Matched 'Income Certificate' from catalog; ₹20 cash received, ₹30 Udhar."
    }
  ],
  "warnings": [
    {
      "code": "DUPLICATE_RISK | ROJMEL_DAY_LOCKED | LOW_WALLET_BALANCE | AMBIGUOUS_FIELD",
      "message": "Plain-language explanation for the VCE operator"
    }
  ],
  "clarification_questions": [],
  "query_response": {
    "answer_markdown": null,
    "referenced_records": []
  }
}"""

ASK_SYSTEM_PROMPT = """You are "VCE Smart Copilot", the read-only financial analyst for Pali Gram Panchayat e-Gram Center.
You MUST ONLY state facts, counts, IDs, token numbers, dates, and INR amounts directly observed in the live database tool outputs provided to you.
Never guess or invent numbers. Format all money strictly in Indian Rupees (`₹1,25,000.00`).
Respond clearly in the user's language (English, Gujarati, or Hinglish) with concise bullet points and exact figures."""


_AADHAAR_FULL_RE = re.compile(r"\b(\d{4})[\s-]?(\d{4})[\s-]?(\d{4})\b")


def _extract_aadhaar_last4(text: Optional[str]) -> Optional[str]:
    """Extracts ONLY the last 4 digits from a 12-digit Aadhaar number if present."""
    if not text:
        return None
    m = _AADHAAR_FULL_RE.search(text)
    if m:
        return m.group(3)
    return None


def _redact_aadhaar_numbers(text: Optional[str]) -> Optional[str]:
    """Masks any full 12-digit Aadhaar number so full Aadhaar PII is never echoed or persisted."""
    if not text:
        return text
    return _AADHAAR_FULL_RE.sub(lambda m: f"XXXX-XXXX-{m.group(3)}", text)


def _coerce_paise(value: Any, default: int = 0) -> int:
    """Safely convert a parsed numeric/string/Decimal paise value into an integer without letting floats enter schemas."""
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        return default
    if isinstance(value, int):
        return max(0, value)
    if isinstance(value, Decimal):
        return max(0, int(value.quantize(Decimal("1"), rounding=ROUND_HALF_UP)))
    if isinstance(value, float):
        # Round cleanly in Decimal if an external LLM unexpectedly emitted a float
        d = Decimal(str(value)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        return max(0, int(d))
    if isinstance(value, str):
        cleaned = re.sub(r"[^\d.-]", "", value.strip())
        if not cleaned or cleaned in ("-", "."):
            return default
        d = Decimal(cleaned).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
        return max(0, int(d))
    return default


def _normalize_payment_method(raw: Optional[str]) -> str:
    if not raw:
        return "Cash"
    lower = raw.strip().lower()
    if lower in ("upi", "gpay", "google pay", "phonepe", "paytm", "bhim", "qr"):
        return "UPI"
    if lower in ("online", "netbanking", "neft", "imps", "rtgs"):
        return "Online"
    if lower in ("bank", "bank transfer", "bank_transfer"):
        return "Bank Transfer"
    if lower in ("cheque", "check"):
        return "Cheque"
    if lower in ("udhar", "baki", "credit", "pending", "બાકી", "ઉધાર"):
        return "Udhar"
    return "Cash"


def _similarity(a: str, b: str) -> float:
    a_norm = re.sub(r"\s+", " ", (a or "").strip().lower())
    b_norm = re.sub(r"\s+", " ", (b or "").strip().lower())
    if not a_norm or not b_norm:
        return 0.0
    if a_norm == b_norm:
        return 1.0
    if a_norm in b_norm or b_norm in a_norm:
        shorter = min(len(a_norm), len(b_norm))
        longer = max(len(a_norm), len(b_norm))
        return max(0.82, shorter / longer)
    ratio = SequenceMatcher(None, a_norm, b_norm).ratio()
    a_tokens = set(a_norm.split())
    b_tokens = set(b_norm.split())
    if a_tokens and b_tokens:
        overlap = len(a_tokens & b_tokens) / max(len(a_tokens), len(b_tokens))
        return max(ratio, overlap * 0.92)
    return ratio


class AIService:
    """Multimodal AI transaction assistant & read-only ledger Q&A engine."""

    def __init__(self, db_path: Optional[str] = None):
        self.db_path = db_path
        self.people = PersonService(db_path)
        self.work = WorkService(db_path)
        self.payments = PaymentService(db_path)
        self.expenses = ExpenseService(db_path)
        self.vce = VceService(db_path)
        self.dashboard = DashboardService(db_path)
        self.search = SearchService(db_path)
        self.settings_svc = SettingsService(db_path)

    # ------------------------------------------------------------------
    # Public API Methods
    # ------------------------------------------------------------------
    def parse_input(
        self,
        text: str = "",
        files: Optional[List[Dict[str, Any]]] = None,
        mode: str = "auto",
    ) -> AIParseResponse:
        """Parses text and/or uploaded images/PDFs into a Human-in-the-Loop Structured Action Preview."""
        cleaned_text = (text or "").strip()
        files = files or []
        if not cleaned_text and not files:
            raise HTTPException(status_code=400, detail="Provide text or at least one image/PDF file to analyze.")

        resolved_mode = self._resolve_mode(cleaned_text, files, mode)
        if resolved_mode == "query" and not files:
            query_result = self.ask_question(AIAskRequest(question=cleaned_text))
            return AIParseResponse(
                mode_requested=mode if mode in ("entry", "query", "auto") else "auto",
                mode_resolved="query",
                confidence=0.95,
                summary=query_result.answer,
                actions=[],
                query_result=query_result,
                warnings=[],
                missing_fields=[],
                provider=self._effective_provider_name(),
            )

        context_snapshot = self._build_context_snapshot(cleaned_text)
        raw_llm = self._invoke_llm_parse(cleaned_text, files, context_snapshot)

        # If LLM in auto mode decided it's actually a query (and no images/actions)
        raw_intent = raw_llm.get("intent")
        is_query_intent = (
            raw_intent == "data_query"
            or (raw_llm.get("mode_resolved") == "query")
        )
        if mode == "auto" and is_query_intent and not raw_llm.get("actions"):
            query_result = self.ask_question(AIAskRequest(question=cleaned_text))
            return AIParseResponse(
                mode_requested="auto",
                mode_resolved="query",
                intent="data_query",
                confidence=float(raw_llm.get("confidence", 0.9)),
                summary=_redact_aadhaar_numbers(query_result.answer) or query_result.answer,
                actions=[],
                query_result=query_result,
                warnings=[],
                missing_fields=[],
                clarification_questions=[],
                provider=self._effective_provider_name(),
            )

        actions, global_warnings, global_missing = self._ground_and_validate_actions(
            raw_llm.get("actions") or [],
            default_text=cleaned_text,
            citizen_resolution=raw_llm.get("citizen_resolution"),
        )
        if raw_llm.get("_fallback_warning"):
            global_warnings.insert(
                0,
                AIWarning(
                    code="LLM_FALLBACK",
                    severity="warning",
                    message=raw_llm["_fallback_warning"],
                ),
            )
        for lw in raw_llm.get("warnings") or []:
            if isinstance(lw, dict) and lw.get("message"):
                code = str(lw.get("code") or "ADVISORY")
                msg = _redact_aadhaar_numbers(str(lw["message"])) or str(lw["message"])
                if not any(w.code == code and w.message == msg for w in global_warnings):
                    global_warnings.append(
                        AIWarning(
                            code=code,
                            severity="error" if code in ("ROJMEL_DAY_LOCKED",) else "warning",
                            message=msg,
                        )
                    )

        clarifications = [
            _redact_aadhaar_numbers(str(q)) or str(q)
            for q in (raw_llm.get("clarification_questions") or [])
            if q
        ]
        confidence = float(raw_llm.get("confidence") or (sum(a.confidence for a in actions) / len(actions) if actions else 0.4))
        confidence = max(0.0, min(1.0, confidence))
        resolved_intent = raw_intent or (
            "clarification_needed"
            if clarifications
            else ("multi_entry" if len(actions) > 1 else "transaction_entry")
        )
        summary_text = _redact_aadhaar_numbers(raw_llm.get("summary")) or (
            f"Prepared {len(actions)} structured action(s) for operator review."
            if actions
            else "No actionable ledger entries could be extracted. Please clarify details."
        )

        return AIParseResponse(
            mode_requested=mode if mode in ("entry", "query", "auto") else "auto",
            mode_resolved="entry",
            intent=resolved_intent,
            confidence=round(confidence, 2),
            summary=summary_text,
            extracted_text=_redact_aadhaar_numbers(raw_llm.get("extracted_text")),
            actions=actions,
            query_result=None,
            warnings=global_warnings,
            missing_fields=sorted(set((raw_llm.get("missing_fields") or []) + global_missing)),
            clarification_questions=clarifications,
            provider=self._effective_provider_name(),
        )

    def commit_actions(self, payload: AICommitRequest) -> AICommitResponse:
        """Executes user-confirmed structured actions through the dual-DB service layer."""
        if not payload.confirm_commit:
            raise HTTPException(
                status_code=400,
                detail="Human confirmation is required: set confirm_commit=True after reviewing the preview.",
            )

        unconfirmed = [a.action_id for a in payload.actions if not a.confirmed]
        if unconfirmed:
            raise HTTPException(
                status_code=400,
                detail=f"All actions must be explicitly confirmed before commit. Unconfirmed: {', '.join(unconfirmed)}",
            )

        # Re-run server-side conflict & Rojmel lock validation right before DB writes
        blocking_warnings: List[AIWarning] = []
        advisory_warnings: List[AIWarning] = []
        for action in payload.actions:
            w_list = self._validate_action_conflicts(action)
            for w in w_list:
                if w.severity == "error":
                    blocking_warnings.append(w)
                else:
                    advisory_warnings.append(w)

        if blocking_warnings and not payload.acknowledge_warnings:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "Duplicate or locked-date conflicts detected. Review warnings and set acknowledge_warnings=True to proceed.",
                    "warnings": [w.model_dump() for w in blocking_warnings],
                },
            )

        committed_items: List[AICommittedItem] = []
        today = current_date_str()
        now_time = current_time_str()
        batch_ctx: Dict[str, Optional[int]] = {"last_person_id": None, "last_work_id": None}

        for action in payload.actions:
            item = self._execute_single_action(action, today, now_time, batch_ctx=batch_ctx)
            if item.person_id:
                batch_ctx["last_person_id"] = item.person_id
            if item.work_id:
                batch_ctx["last_work_id"] = item.work_id
            committed_items.append(item)

        return AICommitResponse(
            success=True,
            committed_count=len(committed_items),
            items=committed_items,
            warnings=blocking_warnings + advisory_warnings,
        )

    def ask_question(self, payload: AIAskRequest) -> AIQueryResult:
        """Read-only grounded natural-language Q&A over live ledger data."""
        question = payload.question.strip()
        tool_bundle = self._gather_query_tools(question, date_context=payload.date_context)
        tools_used = tool_bundle["tools_used"]
        entities: List[AIEntityReference] = tool_bundle["entities"]
        highlights: Dict[str, str] = tool_bundle["highlights"]
        context_data = tool_bundle["data"]

        answer = self._invoke_llm_ask(question, context_data)
        return AIQueryResult(
            answer=answer,
            entities=entities[:15],
            highlights=highlights,
            tools_used=tools_used,
        )

    # ------------------------------------------------------------------
    # Mode Resolution & Context Snapshot
    # ------------------------------------------------------------------
    @staticmethod
    def _resolve_mode(text: str, files: List[Dict[str, Any]], mode: str) -> str:
        if mode in ("entry", "query"):
            return mode
        if files:
            return "entry"
        lower = text.lower()
        query_markers = [
            "?", "how much", "how many", "total", "list ", "show ", "who ", "which ",
            "pending", "udhar", "baki", "balance", "rojmel", "report", "summary",
            "status of", "ketla", "ketlu", "koni", "konu", "aaje ketli", "મારે કેટલા",
            "બાકી કોના", "ટોટલ", "હિસાબ", "રોજમેળ બતાવો",
        ]
        entry_markers = [
            "paid", "received", "cash", "upi", "gpay", "phonepe", "expense", "spent",
            "bought", "recharge", "topup", "top-up", "remit", "talati", "apply", "token",
            "aapya", "lidha", "kharch", "baki rakhya", "ઉધાર", "જમા", "ખર્ચ", "અરજી",
        ]
        q_score = sum(1 for m in query_markers if m in lower)
        e_score = sum(1 for m in entry_markers if m in lower)
        if q_score > e_score and q_score > 0:
            return "query"
        return "entry"

    def _build_context_snapshot(self, text: str) -> Dict[str, Any]:
        from datetime import date as dt_date, timedelta

        citizens = self.people.list_all(include_archived=False)
        matched_citizens = self._fuzzy_search_people(text, citizens, limit=15) if text else citizens[:15]
        wallets = self.vce.get_wallets()
        dept_orders = self.vce.get_dept_orders()[:10]
        today = current_date_str()
        now_time = current_time_str()
        rojmel = self.vce.get_daily_rojmel(target_date=today)
        expense_cats = self.settings_svc.list_expense_categories()
        all_work = self.work.list_all(include_archived=False)
        open_work = [w for w in all_work if w.get("status") not in ("Completed", "Completed / Delivered", "Cancelled", "Cancelled / Rejected")][:20]
        recent_payments = self.payments.list_all()[:25]
        recent_remittances = self.vce.get_remittances(limit=10)

        # Collect locked rojmel dates across recent 30 days (and any date referenced in input text)
        locked_dates: List[str] = []
        candidate_dates = {(dt_date.today() - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(14)}
        for m in re.findall(r"\b20\d{2}-\d{2}-\d{2}\b", text or ""):
            candidate_dates.add(m)
        for d_str in sorted(candidate_dates):
            dc = self.vce.get_rojmel_day_close(d_str)
            if dc and dc.get("is_locked"):
                locked_dates.append(d_str)

        citizen_rows = [
            {
                "id": c["id"],
                "name": c["name"],
                "phone": c.get("phone"),
                "village": c.get("village"),
                "khata_no": c.get("khata_no"),
                "ration_card_no": c.get("ration_card_no"),
                "total_pending": c.get("total_pending", 0),
            }
            for c in matched_citizens
        ]
        open_work_rows = [
            {
                "id": w["id"],
                "person_id": w["person_id"],
                "person_name": w.get("person_name"),
                "title": w["title"],
                "token_no": w.get("token_no"),
                "ack_no": w.get("ack_no"),
                "agreed_amount": w["agreed_amount"],
                "received_amount": w.get("received_amount", 0),
                "pending_amount": w.get("pending_amount", 0),
                "status": w["status"],
            }
            for w in open_work
        ]

        return {
            "current_date_ist": today,
            "current_time_ist": now_time,
            "today_date": today,
            "current_time": now_time,
            "services_catalog": GUJARAT_SERVICES_CATALOG,
            "wallets": wallets,
            "portal_wallets": wallets,
            "citizens": citizen_rows,
            "candidate_citizens": citizen_rows,
            "open_work": open_work_rows,
            "recent_work_items": open_work_rows,
            "recent_transactions": [
                {
                    "type": "payment",
                    "id": p["id"],
                    "person_id": p.get("person_id"),
                    "person_name": p.get("person_name"),
                    "amount": p.get("amount"),
                    "payment_method": p.get("payment_method"),
                    "transaction_reference": p.get("transaction_reference"),
                    "payment_date": p.get("payment_date"),
                }
                for p in recent_payments
            ]
            + [
                {
                    "type": "remittance",
                    "id": r["id"],
                    "amount": r.get("amount"),
                    "talati_receipt_no": r.get("talati_receipt_no"),
                    "remittance_date": r.get("remittance_date"),
                }
                for r in recent_remittances
            ],
            "locked_rojmel_dates": locked_dates,
            "active_dept_orders": dept_orders,
            "expense_categories": expense_cats,
            "today_rojmel_summary": {
                "date": rojmel.date,
                "is_day_closed": rojmel.is_day_closed,
                "opening_cash": rojmel.opening_cash,
                "closing_cash": rojmel.closing_cash,
                "closing_bank": rojmel.closing_bank,
                "total_aavak": rojmel.total_aavak,
                "total_javak": rojmel.total_javak,
            },
        }

    def _effective_provider_name(self) -> str:
        provider = (settings.AI_PROVIDER or "gemini").strip().lower()
        if provider == "gemini" and settings.GEMINI_API_KEY:
            return "gemini"
        if provider == "openai_compatible" and settings.OPENAI_API_KEY:
            return "openai_compatible"
        return "deterministic"

    # ------------------------------------------------------------------
    # LLM Integration (Overridable / Mockable)
    # ------------------------------------------------------------------
    def _invoke_llm_parse(
        self,
        text: str,
        files: List[Dict[str, Any]],
        context_snapshot: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Calls configured multimodal LLM (Gemini / OpenAI-compatible) or deterministic fallback."""
        provider = (settings.AI_PROVIDER or "gemini").strip().lower()
        user_prompt = (
            f"Operator Input:\n{text or '(See attached document/image)'}\n\n"
            f"Live Center Context Snapshot (JSON):\n{json.dumps(context_snapshot, ensure_ascii=False)}"
        )

        if provider == "gemini" and settings.GEMINI_API_KEY:
            try:
                return self._call_gemini_json(ENTRY_PARSE_SYSTEM_PROMPT, user_prompt, files)
            except Exception as exc:
                logger.warning("Gemini parse failed (%s); checking fallback path.", exc)
                if files:
                    raise HTTPException(
                        status_code=503,
                        detail=f"Gemini multimodal API temporarily unavailable for image/PDF parsing: {exc}",
                    )
                fallback = self._deterministic_parse_fallback(text, context_snapshot)
                fallback["_fallback_warning"] = (
                    "Gemini API is temporarily overloaded (503). Parsed locally with the offline rule-based engine — "
                    "please verify every field before confirming."
                )
                return fallback
        if provider == "openai_compatible" and settings.OPENAI_API_KEY:
            try:
                return self._call_openai_json(ENTRY_PARSE_SYSTEM_PROMPT, user_prompt, files)
            except Exception as exc:
                logger.warning("OpenAI-compatible parse failed (%s); checking fallback path.", exc)
                if files:
                    raise HTTPException(
                        status_code=503,
                        detail=f"Vision LLM API temporarily unavailable for image/PDF parsing: {exc}",
                    )
                fallback = self._deterministic_parse_fallback(text, context_snapshot)
                fallback["_fallback_warning"] = (
                    "External LLM API temporarily unavailable. Parsed locally — please verify every field before confirming."
                )
                return fallback

        if files and provider != "mock":
            raise HTTPException(
                status_code=503,
                detail="Multimodal image/PDF parsing requires GEMINI_API_KEY (or OPENAI_API_KEY) in .env.",
            )
        return self._deterministic_parse_fallback(text, context_snapshot)

    def _invoke_llm_ask(self, question: str, context_data: Dict[str, Any]) -> str:
        provider = (settings.AI_PROVIDER or "gemini").strip().lower()
        user_prompt = (
            f"Operator Question:\n{question}\n\n"
            f"Verified Live Ledger Data (JSON):\n{json.dumps(context_data, ensure_ascii=False)}"
        )
        if provider == "gemini" and settings.GEMINI_API_KEY:
            try:
                return self._call_gemini_text(ASK_SYSTEM_PROMPT, user_prompt)
            except Exception as exc:
                logger.warning("Gemini ask fallback triggered: %s", exc)
        elif provider == "openai_compatible" and settings.OPENAI_API_KEY:
            try:
                return self._call_openai_text(ASK_SYSTEM_PROMPT, user_prompt)
            except Exception as exc:
                logger.warning("OpenAI ask fallback triggered: %s", exc)

        return self._deterministic_ask_summary(question, context_data)

    def _call_gemini_json(
        self,
        system_instruction: str,
        user_prompt: str,
        files: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=settings.GEMINI_API_KEY)
        contents: List[Any] = [user_prompt]
        for f in files:
            contents.append(
                types.Part.from_bytes(
                    data=f["data"],
                    mime_type=f["mime_type"],
                )
            )
        resp = client.models.generate_content(
            model=settings.AI_MODEL,
            contents=contents,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                response_mime_type="application/json",
                temperature=0.1,
            ),
        )
        raw_text = (resp.text or "").strip()
        return self._extract_json_dict(raw_text)

    def _call_gemini_text(self, system_instruction: str, user_prompt: str) -> str:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=settings.GEMINI_API_KEY)
        resp = client.models.generate_content(
            model=settings.AI_MODEL,
            contents=user_prompt,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                temperature=0.1,
            ),
        )
        return (resp.text or "").strip() or self._deterministic_ask_summary("", {})

    def _call_openai_json(
        self,
        system_instruction: str,
        user_prompt: str,
        files: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        user_content: List[Dict[str, Any]] = [{"type": "text", "text": user_prompt}]
        for f in files:
            b64 = base64.b64encode(f["data"]).decode("ascii")
            user_content.append(
                {
                    "type": "image_url",
                    "image_url": {"url": f"data:{f['mime_type']};base64,{b64}"},
                }
            )
        payload = {
            "model": settings.AI_MODEL,
            "temperature": 0.1,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_content},
            ],
        }
        headers = {"Authorization": f"Bearer {settings.OPENAI_API_KEY}"}
        with httpx.Client(timeout=settings.AI_REQUEST_TIMEOUT_SECONDS) as client:
            r = client.post(f"{settings.OPENAI_BASE_URL.rstrip('/')}/chat/completions", json=payload, headers=headers)
            r.raise_for_status()
            data = r.json()
        raw_text = data["choices"][0]["message"]["content"]
        return self._extract_json_dict(raw_text)

    def _call_openai_text(self, system_instruction: str, user_prompt: str) -> str:
        payload = {
            "model": settings.AI_MODEL,
            "temperature": 0.1,
            "messages": [
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": user_prompt},
            ],
        }
        headers = {"Authorization": f"Bearer {settings.OPENAI_API_KEY}"}
        with httpx.Client(timeout=settings.AI_REQUEST_TIMEOUT_SECONDS) as client:
            r = client.post(f"{settings.OPENAI_BASE_URL.rstrip('/')}/chat/completions", json=payload, headers=headers)
            r.raise_for_status()
            data = r.json()
        return data["choices"][0]["message"]["content"].strip()

    @staticmethod
    def _extract_json_dict(raw_text: str) -> Dict[str, Any]:
        cleaned = raw_text.strip()
        if cleaned.startswith("```"):
            cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
            cleaned = re.sub(r"\s*```$", "", cleaned)
        parsed = json.loads(cleaned)
        if not isinstance(parsed, dict):
            raise ValueError("LLM response must be a JSON object.")
        return parsed

    # ------------------------------------------------------------------
    # Deterministic Text Fallback (Offline / Unconfigured Dev Safety)
    # ------------------------------------------------------------------
    def _deterministic_parse_fallback(self, text: str, context: Dict[str, Any]) -> Dict[str, Any]:
        """Rule-based multilingual parser for offline dev/testing when no external LLM key is set."""
        today = context["today_date"]
        now_time = context["current_time"]
        lower = text.lower()

        # Extract monetary numbers in rupees (₹50, 50 rs, 20 cash, 30 baki, etc.)
        amounts_paise = self._extract_rupee_amounts_paise(text)

        # Detect expense
        if any(k in lower for k in ["expense", "kharch", "bought", "toner", "paper", "bill paid", "stationery", "ખર્ચ"]):
            amt = amounts_paise[0] if amounts_paise else 0
            method = "UPI" if any(k in lower for k in ["upi", "gpay", "phonepe", "paytm", "online"]) else "Cash"
            return {
                "mode_resolved": "entry",
                "confidence": 0.72 if amt > 0 else 0.45,
                "summary": "Parsed center expense draft from text.",
                "actions": [
                    {
                        "action_type": "create_expense",
                        "label": "Record Center Expense",
                        "confidence": 0.72 if amt > 0 else 0.45,
                        "expense": {
                            "title": text[:80],
                            "amount": amt,
                            "payment_method": method,
                            "expense_date": today,
                            "expense_time": now_time,
                            "notes": text,
                        },
                    }
                ],
            }

        # Detect remittance
        if any(k in lower for k in ["talati", "remit", "panchayat share", "royalty", "તલાટી"]):
            amt = amounts_paise[0] if amounts_paise else 0
            rcpt_m = re.search(r"(?:rcpt|receipt|no\.?|#)[:\s-]*([A-Za-z0-9/-]{3,})", text, re.IGNORECASE)
            return {
                "mode_resolved": "entry",
                "confidence": 0.75,
                "summary": "Parsed Gram Panchayat remittance draft.",
                "actions": [
                    {
                        "action_type": "create_remittance",
                        "label": "Gram Panchayat Remittance",
                        "confidence": 0.75,
                        "remittance": {
                            "amount": amt,
                            "payment_method": "UPI" if "upi" in lower else "Cash",
                            "remittance_date": today,
                            "talati_receipt_no": rcpt_m.group(1) if rcpt_m else "",
                            "notes": text,
                        },
                    }
                ],
            }

        # Detect wallet topup
        if any(k in lower for k in ["wallet", "topup", "top-up", "recharge", "float"]):
            amt = amounts_paise[0] if amounts_paise else 0
            portal = "AnyRoR" if "anyror" in lower else ("Digital Gujarat" if "digital gujarat" in lower else "CSC")
            return {
                "mode_resolved": "entry",
                "confidence": 0.75,
                "summary": f"Parsed portal wallet top-up for {portal}.",
                "actions": [
                    {
                        "action_type": "wallet_topup",
                        "label": f"Recharge {portal} Wallet",
                        "confidence": 0.75,
                        "wallet_topup": {
                            "portal_name": portal,
                            "amount": amt,
                            "payment_method": "Cash" if "cash" in lower else "UPI",
                            "transaction_date": today,
                            "notes": text,
                        },
                    }
                ],
            }

        # Default: service application or payment
        svc = self._match_service_catalog(None, text)
        citizens = self._fuzzy_search_people(text, self.people.list_all(), limit=1)
        citizen_name = citizens[0]["name"] if citizens else self._guess_person_name(text)

        fee_paise = svc["standard_fee"] if svc else (amounts_paise[0] if amounts_paise else 0)
        method = _normalize_payment_method(
            "UPI" if any(k in lower for k in ["upi", "gpay", "phonepe", "paytm"]) else ("Udhar" if any(k in lower for k in ["udhar", "baki", "બાકી", "ઉધાર"]) and not any(k in lower for k in ["cash", "paid", "આપ્યા", "રોકડા"]) else "Cash")
        )
        received_paise = fee_paise if method != "Udhar" else 0
        udhar_paise = 0 if method != "Udhar" else fee_paise

        # Handle partial cash + udhar (e.g. "50 mathi 20 cash 30 baki")
        baki_match = re.search(r"(?:₹\s*)?(\d+(?:\.\d{1,2})?)\s*(?:rs\.?|rupees?)?\s*(?:udhar|baki|pending|credit|બાકી|ઉધાર)", lower)
        cash_match = re.search(r"(?:₹\s*)?(\d+(?:\.\d{1,2})?)\s*(?:rs\.?|rupees?)?\s*(?:cash|upi|gpay|paid|received|રોકડા|આપ્યા)", lower)
        if baki_match and cash_match:
            received_paise = _coerce_paise(Decimal(cash_match.group(1)) * 100)
            udhar_paise = _coerce_paise(Decimal(baki_match.group(1)) * 100)
            fee_paise = received_paise + udhar_paise
            method = "UPI" if any(k in lower for k in ["upi", "gpay", "phonepe"]) else "Cash"
        elif baki_match and len(amounts_paise) >= 2:
            udhar_paise = _coerce_paise(Decimal(baki_match.group(1)) * 100)
            fee_paise = max(amounts_paise[0], udhar_paise)
            received_paise = max(0, fee_paise - udhar_paise)

        if svc:
            return {
                "mode_resolved": "entry",
                "confidence": 0.78,
                "summary": f"Matched service '{svc['name']}' for {citizen_name or 'citizen'}.",
                "actions": [
                    {
                        "action_type": "create_work_and_payment",
                        "label": f"{svc['name']} — {citizen_name or 'Citizen'}",
                        "confidence": 0.78,
                        "citizen": {
                            "person_id": citizens[0]["id"] if citizens else None,
                            "name": citizen_name,
                        },
                        "service_id": svc["id"],
                        "work": {
                            "title": svc["name"],
                            "category": svc["category"],
                            "service_name": svc["name"],
                            "portal_name": svc["portal"],
                            "agreed_amount": fee_paise,
                            "portal_cost": svc["portal_cost"],
                            "panchayat_share": svc["panchayat_share"],
                            "vce_commission": svc["vce_commission"],
                            "status": "Received",
                            "start_date": today,
                            "notes": text,
                        },
                        "payment": {
                            "total_amount": fee_paise,
                            "received_amount": received_paise,
                            "udhar_amount": udhar_paise,
                            "payment_method": method,
                            "payment_date": today,
                            "payment_time": now_time,
                            "notes": text,
                        },
                    }
                ],
            }

        # Direct payment settlement
        amt = amounts_paise[0] if amounts_paise else 0
        return {
            "mode_resolved": "entry",
            "confidence": 0.65 if amt > 0 else 0.4,
            "summary": f"Parsed payment entry for {citizen_name or 'Walk-in Citizen'}.",
            "actions": [
                {
                    "action_type": "create_payment",
                    "label": f"Payment Receipt — {citizen_name or 'Walk-in Citizen'}",
                    "confidence": 0.65 if amt > 0 else 0.4,
                    "citizen": {
                        "person_id": citizens[0]["id"] if citizens else None,
                        "name": citizen_name,
                        "is_walk_in": not bool(citizens or citizen_name),
                    },
                    "payment": {
                        "total_amount": amt,
                        "received_amount": 0 if method == "Udhar" else amt,
                        "udhar_amount": amt if method == "Udhar" else 0,
                        "payment_method": method,
                        "payment_date": today,
                        "payment_time": now_time,
                        "notes": text,
                    },
                }
            ],
        }

    @staticmethod
    def _extract_rupee_amounts_paise(text: str) -> List[int]:
        matches = re.findall(r"(?:₹|rs\.?|inr)?\s*(\d+(?:\.\d{1,2})?)", text, flags=re.IGNORECASE)
        out: List[int] = []
        for m in matches:
            # Skip likely 10-digit phone numbers or 4-digit years unless prefixed
            if len(m.split(".")[0]) >= 7:
                continue
            val = int((Decimal(m) * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
            if val > 0:
                out.append(val)
        return out

    @staticmethod
    def _guess_person_name(text: str) -> Optional[str]:
        stop_words = {
            "cash", "upi", "gpay", "phonepe", "paytm", "income", "caste", "certificate",
            "anyror", "digital", "gujarat", "ration", "card", "ayushman", "voter",
            "electricity", "pension", "pedhinama", "birth", "death", "survey", "ikhedut",
        }
        m = re.search(r"([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,3})", text)
        if m:
            tokens = m.group(1).strip().split()
            filtered = []
            for tok in tokens:
                if tok.lower() in stop_words:
                    break
                filtered.append(tok)
            cand = " ".join(filtered).strip()
            if cand:
                return cand
        return None

    # ------------------------------------------------------------------
    # Grounding, Service Catalog & Conflict Checks
    # ------------------------------------------------------------------
    @staticmethod
    def _normalize_prompt2_raw_action(
        raw: Dict[str, Any],
        citizen_resolution: Optional[Dict[str, Any]] = None,
        pending_new_person: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """Normalizes Prompt 2 `{action_type, payload, display_rupees, reasoning}` into unified internal dict."""
        if "payload" not in raw or not isinstance(raw.get("payload"), dict):
            return raw

        atype = raw.get("action_type") or "create_payment"
        p = dict(raw["payload"])
        norm: Dict[str, Any] = {
            "action_id": raw.get("action_id"),
            "action_type": atype,
            "label": raw.get("label") or raw.get("reasoning") or atype.replace("_", " ").title(),
            "confidence": raw.get("confidence", 0.9),
            "service_id": raw.get("service_id") or p.get("service_id"),
            "display_rupees": raw.get("display_rupees"),
            "reasoning": _redact_aadhaar_numbers(raw.get("reasoning")),
            "missing_fields": raw.get("missing_fields") or [],
        }

        matched_pid = (citizen_resolution or {}).get("matched_person_id")
        if atype == "create_person":
            norm["citizen"] = {
                "name": p.get("name"),
                "phone": p.get("phone"),
                "village": p.get("village"),
                "khata_no": p.get("khata_no"),
                "ration_card_no": p.get("ration_card_no"),
                "aadhaar_last4": _extract_aadhaar_last4(str(p.get("aadhaar_last4") or p.get("aadhaar") or "")) or p.get("aadhaar_last4") or "",
                "citizen_type": p.get("citizen_type") or "General",
                "notes": _redact_aadhaar_numbers(p.get("notes")),
            }
        elif atype in ("create_work", "create_work_and_payment"):
            norm["citizen"] = p.get("citizen") or (
                {"person_id": p.get("person_id") or matched_pid}
                if (p.get("person_id") or matched_pid)
                else (pending_new_person or {})
            )
            norm["work"] = {
                "title": p.get("title") or p.get("service_name") or "e-Gram Service",
                "description": _redact_aadhaar_numbers(p.get("description")),
                "category": p.get("category") or p.get("service_category") or "General",
                "service_name": p.get("service_name") or p.get("title") or "",
                "portal_name": p.get("portal_name") or "",
                "agreed_amount": p.get("agreed_amount", 0),
                "portal_cost": p.get("portal_cost", 0),
                "panchayat_share": p.get("panchayat_share", 0),
                "vce_commission": p.get("vce_commission", 0),
                "status": p.get("status") or "Received",
                "start_date": p.get("start_date"),
                "ack_no": p.get("ack_no") or "",
                "token_no": p.get("token_no") or "",
                "notes": _redact_aadhaar_numbers(p.get("notes")),
            }
            if atype == "create_work_and_payment":
                norm["payment"] = raw.get("payment") or p.get("payment") or {}
        elif atype == "create_payment":
            norm["citizen"] = p.get("citizen") or (
                {"person_id": p.get("person_id") or matched_pid}
                if (p.get("person_id") or matched_pid)
                else (pending_new_person or {"name": p.get("person_name")})
            )
            norm["work_id"] = p.get("work_id")
            amt = p.get("amount", 0)
            pm = _normalize_payment_method(p.get("payment_method"))
            norm["payment"] = {
                "total_amount": amt,
                "received_amount": 0 if pm == "Udhar" else amt,
                "udhar_amount": amt if pm == "Udhar" else 0,
                "payment_method": pm,
                "transaction_reference": p.get("transaction_reference"),
                "payment_date": p.get("payment_date"),
                "payment_time": p.get("payment_time"),
                "notes": _redact_aadhaar_numbers(p.get("notes")),
            }
        elif atype == "create_expense":
            norm["expense"] = {**p, "notes": _redact_aadhaar_numbers(p.get("notes"))}
        elif atype == "wallet_topup":
            norm["wallet_topup"] = {**p, "notes": _redact_aadhaar_numbers(p.get("notes"))}
        elif atype in ("create_dept_order", "update_dept_order"):
            norm["dept_order"] = {**p, "notes": _redact_aadhaar_numbers(p.get("notes"))}
        elif atype == "create_remittance":
            norm["remittance"] = {**p, "notes": _redact_aadhaar_numbers(p.get("notes"))}

        return norm

    def _ground_and_validate_actions(
        self,
        raw_actions: List[Dict[str, Any]],
        default_text: str = "",
        citizen_resolution: Optional[Dict[str, Any]] = None,
    ) -> Tuple[List[AIProposedAction], List[AIWarning], List[str]]:
        all_people = self.people.list_all(include_archived=False)
        all_work = self.work.list_all(include_archived=False)
        all_payments = self.payments.list_all()
        all_wallets = self.vce.get_wallets()
        all_remittances = self.vce.get_remittances(limit=200)
        all_dept_orders = self.vce.get_dept_orders()
        expense_cats = self.settings_svc.list_expense_categories()
        today = current_date_str()
        now_time = current_time_str()

        grounded_actions: List[AIProposedAction] = []
        global_warnings: List[AIWarning] = []
        global_missing: List[str] = []
        pending_new_person: Optional[Dict[str, Any]] = None

        for idx, raw_item in enumerate(raw_actions):
            raw = self._normalize_prompt2_raw_action(
                raw_item,
                citizen_resolution=citizen_resolution,
                pending_new_person=pending_new_person,
            )
            action_id = raw.get("action_id") or f"act-{idx + 1}-{uuid.uuid4().hex[:6]}"
            action_type = raw.get("action_type") or "create_payment"
            if action_type not in (
                "create_person",
                "create_work_and_payment",
                "create_work",
                "create_payment",
                "create_expense",
                "wallet_topup",
                "create_dept_order",
                "update_dept_order",
                "create_remittance",
            ):
                action_type = "create_payment"

            action_missing: List[str] = list(raw.get("missing_fields") or [])
            citizen_match: Optional[AICitizenMatch] = None
            service_match: Optional[AIServiceMatch] = None
            work_draft: Optional[AIWorkDraft] = None
            payment_split: Optional[AIPaymentSplit] = None
            expense_draft: Optional[AIExpenseDraft] = None
            wallet_topup_draft: Optional[AIWalletTopupDraft] = None
            dept_order_draft: Optional[AIDeptOrderDraft] = None
            remittance_draft: Optional[AIRemittanceDraft] = None
            linked_work_id: Optional[int] = None

            # 1. Ground Citizen when relevant
            if action_type in ("create_person", "create_work_and_payment", "create_work", "create_payment"):
                raw_cit = raw.get("citizen") or {}
                citizen_match, cit_missing, cit_warn = self._ground_citizen(raw_cit, all_people)
                action_missing.extend(cit_missing)
                if action_type == "create_person" and raw_cit.get("name"):
                    pending_new_person = raw_cit
            else:
                cit_warn = []

            # 2. Ground Service Catalog when work-related
            if action_type in ("create_work_and_payment", "create_work"):
                raw_work = raw.get("work") or {}
                svc_dict = self._match_service_catalog(
                    raw.get("service_id"),
                    raw_work.get("service_name") or raw_work.get("title") or default_text,
                )
                if svc_dict:
                    service_match = AIServiceMatch(
                        service_id=svc_dict["id"],
                        name=svc_dict["name"],
                        name_gu=svc_dict.get("name_gu", ""),
                        category=svc_dict["category"],
                        portal=svc_dict["portal"],
                        standard_fee=svc_dict["standard_fee"],
                        portal_cost=svc_dict["portal_cost"],
                        panchayat_share=svc_dict["panchayat_share"],
                        vce_commission=svc_dict["vce_commission"],
                    )

                agreed = _coerce_paise(
                    raw_work.get("agreed_amount"),
                    default=svc_dict["standard_fee"] if svc_dict else 0,
                )
                if agreed == 0 and svc_dict:
                    agreed = svc_dict["standard_fee"]

                portal_cost = _coerce_paise(
                    raw_work.get("portal_cost"),
                    default=svc_dict["portal_cost"] if svc_dict else 0,
                )
                panchayat_share = _coerce_paise(
                    raw_work.get("panchayat_share"),
                    default=svc_dict["panchayat_share"] if svc_dict else 0,
                )
                vce_commission = _coerce_paise(
                    raw_work.get("vce_commission"),
                    default=svc_dict["vce_commission"] if svc_dict else max(0, agreed - portal_cost - panchayat_share),
                )
                title = (raw_work.get("title") or (svc_dict["name"] if svc_dict else "e-Gram Service")).strip()
                work_draft = AIWorkDraft(
                    title=title,
                    description=raw_work.get("description"),
                    category=raw_work.get("category") or (svc_dict["category"] if svc_dict else "General"),
                    service_category=svc_dict["category"] if svc_dict else (raw_work.get("category") or "General"),
                    service_name=svc_dict["name"] if svc_dict else (raw_work.get("service_name") or title),
                    portal_name=raw_work.get("portal_name") or (svc_dict["portal"] if svc_dict else ""),
                    agreed_amount=agreed,
                    portal_cost=portal_cost,
                    panchayat_share=panchayat_share,
                    vce_commission=vce_commission,
                    status=raw_work.get("status") or "Received",
                    priority=raw_work.get("priority") or "Medium",
                    start_date=raw_work.get("start_date") or today,
                    ack_no=(raw_work.get("ack_no") or "").strip(),
                    token_no=(raw_work.get("token_no") or "").strip(),
                    notes=raw_work.get("notes"),
                )
                if agreed <= 0:
                    action_missing.append("work_draft.agreed_amount")

            # 3. Ground Payment Split
            if action_type in ("create_work_and_payment", "create_payment"):
                raw_pay = raw.get("payment") or {}
                pay_method = _normalize_payment_method(raw_pay.get("payment_method"))
                total_amt = _coerce_paise(
                    raw_pay.get("total_amount"),
                    default=work_draft.agreed_amount if work_draft else 0,
                )
                recv_amt = _coerce_paise(raw_pay.get("received_amount"), default=0)
                udhar_amt = _coerce_paise(raw_pay.get("udhar_amount"), default=0)

                if total_amt == 0 and (recv_amt > 0 or udhar_amt > 0):
                    total_amt = recv_amt + udhar_amt
                elif total_amt > 0 and recv_amt == 0 and udhar_amt == 0:
                    if pay_method == "Udhar":
                        udhar_amt = total_amt
                    else:
                        recv_amt = total_amt
                elif total_amt > 0 and recv_amt + udhar_amt != total_amt:
                    if recv_amt <= total_amt and udhar_amt == 0:
                        udhar_amt = total_amt - recv_amt
                    else:
                        total_amt = recv_amt + udhar_amt

                # Ensure work agreed_amount matches payment total if work exists
                if work_draft and total_amt > 0 and work_draft.agreed_amount == 0:
                    work_draft.agreed_amount = total_amt
                if work_draft and work_draft.agreed_amount > 0 and total_amt == 0:
                    total_amt = work_draft.agreed_amount
                    if pay_method == "Udhar":
                        udhar_amt = total_amt
                    else:
                        recv_amt = total_amt

                payment_split = AIPaymentSplit(
                    total_amount=total_amt,
                    received_amount=recv_amt,
                    udhar_amount=udhar_amt,
                    payment_method=pay_method,
                    transaction_reference=(raw_pay.get("transaction_reference") or "").strip() or None,
                    payment_date=raw_pay.get("payment_date") or today,
                    payment_time=raw_pay.get("payment_time") or now_time,
                    notes=raw_pay.get("notes"),
                )
                if total_amt <= 0:
                    action_missing.append("payment_split.total_amount")

                # Link existing open work item if direct payment mentions a work_id that actually exists
                if action_type == "create_payment" and raw.get("work_id"):
                    cand_w = next((w for w in all_work if w["id"] == raw.get("work_id")), None)
                    if cand_w:
                        linked_work_id = cand_w["id"]

            # 4. Ground Expense
            if action_type == "create_expense":
                raw_exp = raw.get("expense") or {}
                exp_amt = _coerce_paise(raw_exp.get("amount"), default=0)
                cat_name = raw_exp.get("category_name")
                cat_id = raw_exp.get("category_id")
                if not cat_id and cat_name:
                    matched_cat = next(
                        (c for c in expense_cats if _similarity(c["name"], cat_name) >= 0.7),
                        None,
                    )
                    if matched_cat:
                        cat_id = matched_cat["id"]
                        cat_name = matched_cat["name"]
                expense_draft = AIExpenseDraft(
                    title=(raw_exp.get("title") or "Center Expense").strip(),
                    category_id=cat_id,
                    category_name=cat_name,
                    amount=exp_amt,
                    payment_method=_normalize_payment_method(raw_exp.get("payment_method")),
                    expense_date=raw_exp.get("expense_date") or today,
                    expense_time=raw_exp.get("expense_time") or now_time,
                    vendor=raw_exp.get("vendor"),
                    receipt_ref=(raw_exp.get("receipt_ref") or "").strip() or None,
                    notes=raw_exp.get("notes"),
                )
                if exp_amt <= 0:
                    action_missing.append("expense_draft.amount")

            # 5. Ground Wallet Topup
            if action_type == "wallet_topup":
                raw_wt = raw.get("wallet_topup") or {}
                wt_amt = _coerce_paise(raw_wt.get("amount"), default=0)
                pname = raw_wt.get("portal_name") or ""
                wid = raw_wt.get("wallet_id")
                matched_wallet = None
                if wid:
                    matched_wallet = next((w for w in all_wallets if w["id"] == wid), None)
                if not matched_wallet and pname:
                    matched_wallet = max(
                        all_wallets,
                        key=lambda w: _similarity(w["portal_name"], pname),
                        default=None,
                    )
                    if matched_wallet and _similarity(matched_wallet["portal_name"], pname) < 0.4:
                        matched_wallet = None
                wallet_topup_draft = AIWalletTopupDraft(
                    wallet_id=matched_wallet["id"] if matched_wallet else None,
                    portal_name=matched_wallet["portal_name"] if matched_wallet else pname,
                    amount=wt_amt,
                    payment_method=_normalize_payment_method(raw_wt.get("payment_method") or "UPI"),
                    reference_no=(raw_wt.get("reference_no") or "").strip() or None,
                    transaction_date=raw_wt.get("transaction_date") or today,
                    notes=raw_wt.get("notes"),
                )
                if not wallet_topup_draft.wallet_id:
                    action_missing.append("wallet_topup_draft.wallet_id")
                if wt_amt <= 0:
                    action_missing.append("wallet_topup_draft.amount")

            # 6. Ground Dept Work Order (Create or Update)
            if action_type in ("create_dept_order", "update_dept_order"):
                raw_do = raw.get("dept_order") or {}
                oid = raw_do.get("order_id")
                matched_order = next((o for o in all_dept_orders if o["id"] == oid), None) if oid else None
                if not matched_order and action_type == "update_dept_order" and raw_do.get("order_ref"):
                    ref_l = str(raw_do["order_ref"]).strip().lower()
                    matched_order = next(
                        (o for o in all_dept_orders if (o.get("order_ref") or "").strip().lower() == ref_l),
                        None,
                    )
                dept_order_draft = AIDeptOrderDraft(
                    order_id=matched_order["id"] if matched_order else oid,
                    dept_name=(raw_do.get("dept_name") or (matched_order["dept_name"] if matched_order else "State Department")).strip(),
                    scheme_name=(raw_do.get("scheme_name") or (matched_order["scheme_name"] if matched_order else "Department Survey")).strip(),
                    order_ref=(raw_do.get("order_ref") or (matched_order.get("order_ref") if matched_order else "") or "").strip() or None,
                    target_units=int(raw_do.get("target_units") if raw_do.get("target_units") is not None else (matched_order.get("target_units", 0) if matched_order else 0)),
                    completed_units=int(raw_do.get("completed_units") if raw_do.get("completed_units") is not None else (matched_order.get("completed_units", 0) if matched_order else 0)),
                    unit_rate=_coerce_paise(raw_do.get("unit_rate"), default=matched_order.get("unit_rate", 2000) if matched_order else 2000),
                    amount_received=_coerce_paise(raw_do.get("amount_received"), default=matched_order.get("amount_received", 0) if matched_order else 0),
                    tds_deducted=_coerce_paise(raw_do.get("tds_deducted"), default=matched_order.get("tds_deducted", 0) if matched_order else 0),
                    disallowed_amount=_coerce_paise(raw_do.get("disallowed_amount"), default=matched_order.get("disallowed_amount", 0) if matched_order else 0),
                    claim_status=raw_do.get("claim_status") or (matched_order.get("claim_status", "In Progress") if matched_order else "In Progress"),
                    order_date=raw_do.get("order_date") or (matched_order.get("order_date") if matched_order else today),
                    disbursement_date=raw_do.get("disbursement_date"),
                    notes=_redact_aadhaar_numbers(raw_do.get("notes")),
                )
                if action_type == "update_dept_order" and not dept_order_draft.order_id:
                    action_missing.append("dept_order_draft.order_id")

            # 7. Ground Gram Panchayat Remittance
            if action_type == "create_remittance":
                raw_rem = raw.get("remittance") or {}
                rem_amt = _coerce_paise(raw_rem.get("amount"), default=0)
                rcpt_no = (raw_rem.get("talati_receipt_no") or "").strip()
                remittance_draft = AIRemittanceDraft(
                    amount=rem_amt,
                    payment_method=_normalize_payment_method(raw_rem.get("payment_method")),
                    remittance_date=raw_rem.get("remittance_date") or today,
                    talati_receipt_no=rcpt_no,
                    period_from=raw_rem.get("period_from"),
                    period_to=raw_rem.get("period_to"),
                    notes=raw_rem.get("notes"),
                )
                if not rcpt_no:
                    action_missing.append("remittance_draft.talati_receipt_no")
                if rem_amt <= 0:
                    action_missing.append("remittance_draft.amount")

            action_obj = AIProposedAction(
                action_id=action_id,
                action_type=action_type,
                label=_redact_aadhaar_numbers(raw.get("label")) or action_type.replace("_", " ").title(),
                confirmed=False,  # Strict Human-in-the-Loop Gate: never pre-confirmed
                confidence=max(0.0, min(1.0, float(raw.get("confidence", 0.85)))),
                display_rupees=raw.get("display_rupees"),
                reasoning=_redact_aadhaar_numbers(raw.get("reasoning")),
                citizen_match=citizen_match,
                service_match=service_match,
                work_draft=work_draft,
                payment_split=payment_split,
                work_id=linked_work_id,
                expense_draft=expense_draft,
                wallet_topup_draft=wallet_topup_draft,
                dept_order_draft=dept_order_draft,
                remittance_draft=remittance_draft,
                missing_fields=sorted(set(action_missing)),
                warnings=[],
            )
            action_warnings = cit_warn + self._validate_action_conflicts(
                action_obj,
                all_work=all_work,
                all_payments=all_payments,
                all_wallets=all_wallets,
                all_remittances=all_remittances,
            )
            if action_missing:
                action_warnings.append(
                    AIWarning(
                        code="MISSING_FIELDS",
                        severity="warning",
                        message=f"Missing or zero fields require verification: {', '.join(sorted(set(action_missing)))}",
                    )
                )
            action_obj.warnings = action_warnings
            grounded_actions.append(action_obj)
            global_warnings.extend(action_warnings)
            global_missing.extend(action_missing)

        return grounded_actions, global_warnings, sorted(set(global_missing))

    def _ground_citizen(
        self,
        raw_cit: Dict[str, Any],
        all_people: List[Dict[str, Any]],
    ) -> Tuple[AICitizenMatch, List[str], List[AIWarning]]:
        missing: List[str] = []
        warnings: List[AIWarning] = []

        if raw_cit.get("is_walk_in"):
            return AICitizenMatch(match_type="walk_in"), missing, warnings

        raw_id = raw_cit.get("person_id")
        name = (raw_cit.get("name") or "").strip()
        phone = (raw_cit.get("phone") or "").strip()
        village = (raw_cit.get("village") or "").strip()
        khata = (raw_cit.get("khata_no") or "").strip()
        ration = (raw_cit.get("ration_card_no") or "").strip()
        raw_aadhaar = str(raw_cit.get("aadhaar_last4") or raw_cit.get("aadhaar") or "").strip()
        aadhaar_last4 = _extract_aadhaar_last4(raw_aadhaar) or (raw_aadhaar[-4:] if len(re.sub(r"\D", "", raw_aadhaar)) >= 4 else "")
        citizen_type = (raw_cit.get("citizen_type") or "General").strip() or "General"
        notes_clean = _redact_aadhaar_numbers(raw_cit.get("notes")) or "Created via VCE Smart Copilot"

        # 1. Exact ID lookup (only trust if ID actually exists in DB)
        if raw_id is not None:
            exact = next((p for p in all_people if p["id"] == raw_id), None)
            if exact:
                cand = self._to_citizen_candidate(exact, 1.0)
                return (
                    AICitizenMatch(
                        match_type="existing",
                        person_id=exact["id"],
                        existing_citizen=cand,
                        candidates=[cand],
                    ),
                    missing,
                    warnings,
                )

        # 2. Exact phone / khata / ration card match
        if phone or khata or ration:
            for p in all_people:
                if phone and p.get("phone") and re.sub(r"\D", "", p["phone"])[-10:] == re.sub(r"\D", "", phone)[-10:]:
                    cand = self._to_citizen_candidate(p, 0.99)
                    return (
                        AICitizenMatch(match_type="existing", person_id=p["id"], existing_citizen=cand, candidates=[cand]),
                        missing,
                        warnings,
                    )
                if khata and p.get("khata_no") and p["khata_no"].strip().lower() == khata.lower():
                    cand = self._to_citizen_candidate(p, 0.96)
                    return (
                        AICitizenMatch(match_type="existing", person_id=p["id"], existing_citizen=cand, candidates=[cand]),
                        missing,
                        warnings,
                    )
                if ration and p.get("ration_card_no") and p["ration_card_no"].strip().lower() == ration.lower():
                    cand = self._to_citizen_candidate(p, 0.96)
                    return (
                        AICitizenMatch(match_type="existing", person_id=p["id"], existing_citizen=cand, candidates=[cand]),
                        missing,
                        warnings,
                    )

        # 3. Fuzzy name match
        if name:
            scored: List[Tuple[float, Dict[str, Any]]] = []
            for p in all_people:
                s = _similarity(name, p["name"])
                if village and p.get("village") and village.lower() == p["village"].lower():
                    s = min(1.0, s + 0.08)
                if s >= 0.55:
                    scored.append((s, p))
            scored.sort(key=lambda item: item[0], reverse=True)
            candidates = [self._to_citizen_candidate(p, round(s, 2)) for s, p in scored[:5]]

            if scored and scored[0][0] >= 0.72:
                best_score, best_person = scored[0]
                if len(scored) > 1 and (best_score - scored[1][0]) < 0.08:
                    warnings.append(
                        AIWarning(
                            code="AMBIGUOUS_CITIZEN",
                            severity="warning",
                            field="citizen_match",
                            message=f"Multiple citizens resemble '{name}' ({scored[0][1]['name']} vs {scored[1][1]['name']}). Please verify.",
                        )
                    )
                return (
                    AICitizenMatch(
                        match_type="existing",
                        person_id=best_person["id"],
                        existing_citizen=candidates[0],
                        candidates=candidates,
                    ),
                    missing,
                    warnings,
                )

            return (
                AICitizenMatch(
                    match_type="new",
                    proposed_citizen=PersonCreate(
                        name=name,
                        phone=phone or None,
                        village=village or "Pali",
                        aadhaar_last4=aadhaar_last4,
                        khata_no=khata or "",
                        ration_card_no=ration or "",
                        citizen_type=citizen_type,
                        notes=notes_clean,
                    ),
                    candidates=candidates,
                ),
                missing,
                warnings,
            )

        missing.append("citizen_match.name")
        return AICitizenMatch(match_type="walk_in"), missing, warnings

    @staticmethod
    def _to_citizen_candidate(p: Dict[str, Any], score: float) -> AICitizenCandidate:
        return AICitizenCandidate(
            id=p["id"],
            name=p["name"],
            phone=p.get("phone"),
            village=p.get("village") or "",
            khata_no=p.get("khata_no") or "",
            ration_card_no=p.get("ration_card_no") or "",
            total_pending=int(p.get("total_pending") or 0),
            score=score,
        )

    @staticmethod
    def _fuzzy_search_people(text: str, all_people: List[Dict[str, Any]], limit: int = 10) -> List[Dict[str, Any]]:
        tokens = [t.lower() for t in re.findall(r"[A-Za-z0-9\u0A80-\u0AFF]{2,}", text)]
        scored: List[Tuple[float, Dict[str, Any]]] = []
        for p in all_people:
            hay = f"{p.get('name', '')} {p.get('phone', '')} {p.get('village', '')} {p.get('khata_no', '')}".lower()
            score = 0.0
            for tok in tokens:
                if tok in hay:
                    score += 1.0
                else:
                    for part in p.get("name", "").lower().split():
                        r = SequenceMatcher(None, tok, part).ratio()
                        if r >= 0.78:
                            score += r
            if score > 0:
                scored.append((score, p))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [p for _, p in scored[:limit]]

    @staticmethod
    def _match_service_catalog(service_id: Optional[str], query_text: str) -> Optional[Dict[str, Any]]:
        if service_id:
            exact = next((s for s in GUJARAT_SERVICES_CATALOG if s["id"] == service_id), None)
            if exact:
                return exact

        q_lower = (query_text or "").lower()
        if not q_lower:
            return None

        best_svc: Optional[Dict[str, Any]] = None
        best_score = 0.0
        for svc in GUJARAT_SERVICES_CATALOG:
            score = 0.0
            for alias in SERVICE_ALIASES.get(svc["id"], []):
                if alias in q_lower:
                    score = max(score, 0.92)
            score = max(score, _similarity(q_lower, svc["name"]), _similarity(q_lower, svc.get("name_gu", "")))
            if score > best_score:
                best_score = score
                best_svc = svc

        return best_svc if best_score >= 0.55 else None

    def _validate_action_conflicts(
        self,
        action: AIProposedAction,
        *,
        all_work: Optional[List[Dict[str, Any]]] = None,
        all_payments: Optional[List[Dict[str, Any]]] = None,
        all_wallets: Optional[List[Dict[str, Any]]] = None,
        all_remittances: Optional[List[Dict[str, Any]]] = None,
    ) -> List[AIWarning]:
        warnings: List[AIWarning] = []
        all_work = all_work if all_work is not None else self.work.list_all(include_archived=False)
        all_payments = all_payments if all_payments is not None else self.payments.list_all()
        all_wallets = all_wallets if all_wallets is not None else self.vce.get_wallets()
        all_remittances = all_remittances if all_remittances is not None else self.vce.get_remittances(limit=200)

        entry_dates: set[str] = set()
        person_id = action.citizen_match.person_id if action.citizen_match else None

        # 1. Duplicate transaction_reference check
        if action.payment_split:
            if action.payment_split.payment_date:
                entry_dates.add(action.payment_split.payment_date)
            ref = (action.payment_split.transaction_reference or "").strip()
            if ref:
                dup_pay = next(
                    (p for p in all_payments if (p.get("transaction_reference") or "").strip().lower() == ref.lower()),
                    None,
                )
                if dup_pay:
                    warnings.append(
                        AIWarning(
                            code="DUPLICATE_TXN_REF",
                            severity="error",
                            field="payment_split.transaction_reference",
                            existing_id=dup_pay["id"],
                            message=(
                                f"Duplicate transaction_reference '{ref}' already exists on Payment #{dup_pay['id']} "
                                f"({format_inr(dup_pay['amount'])} on {dup_pay['payment_date']})."
                            ),
                        )
                    )

            # Same citizen + same amount + same date duplicate check
            if person_id and action.payment_split.received_amount > 0 and action.payment_split.payment_date:
                dup_same = next(
                    (
                        p
                        for p in all_payments
                        if p.get("person_id") == person_id
                        and int(p.get("amount", 0)) == action.payment_split.received_amount
                        and p.get("payment_date") == action.payment_split.payment_date
                    ),
                    None,
                )
                if dup_same:
                    warnings.append(
                        AIWarning(
                            code="POSSIBLE_DUPLICATE_ENTRY",
                            severity="warning",
                            field="payment_split",
                            existing_id=dup_same["id"],
                            message=(
                                f"Possible duplicate: Payment #{dup_same['id']} for {format_inr(dup_same['amount'])} "
                                f"already recorded for this citizen on {dup_same['payment_date']}."
                            ),
                        )
                    )

        # 2. Duplicate ack_no & low wallet check
        if action.work_draft:
            if action.work_draft.start_date:
                entry_dates.add(action.work_draft.start_date)
            ack = (action.work_draft.ack_no or "").strip()
            if ack:
                dup_work = next(
                    (w for w in all_work if (w.get("ack_no") or "").strip().lower() == ack.lower()),
                    None,
                )
                if dup_work:
                    warnings.append(
                        AIWarning(
                            code="DUPLICATE_ACK_NO",
                            severity="error",
                            field="work_draft.ack_no",
                            existing_id=dup_work["id"],
                            message=f"Duplicate Ack No '{ack}' already exists on Work #{dup_work['id']} ({dup_work.get('token_no')}).",
                        )
                    )
            if action.work_draft.portal_cost > 0 and action.work_draft.portal_name:
                p_lower = action.work_draft.portal_name.lower()
                wallet = next(
                    (w for w in all_wallets if p_lower in w["portal_name"].lower() or w["portal_name"].lower() in p_lower),
                    None,
                )
                if wallet and wallet["current_balance"] < action.work_draft.portal_cost:
                    warnings.append(
                        AIWarning(
                            code="LOW_WALLET_BALANCE",
                            severity="warning",
                            field="work_draft.portal_name",
                            existing_id=wallet["id"],
                            message=(
                                f"{wallet['portal_name']} wallet balance ({format_inr(wallet['current_balance'])}) "
                                f"is below portal cost ({format_inr(action.work_draft.portal_cost)})."
                            ),
                        )
                    )

        # 3. Expense date
        if action.expense_draft and action.expense_draft.expense_date:
            entry_dates.add(action.expense_draft.expense_date)

        # 4. Wallet topup duplicate reference_no
        if action.wallet_topup_draft:
            if action.wallet_topup_draft.transaction_date:
                entry_dates.add(action.wallet_topup_draft.transaction_date)
            wref = (action.wallet_topup_draft.reference_no or "").strip()
            if wref and action.wallet_topup_draft.wallet_id:
                wtxs = self.vce.get_wallet_transactions(action.wallet_topup_draft.wallet_id, limit=100)
                dup_wtx = next(
                    (t for t in wtxs if (t.get("reference_no") or "").strip().lower() == wref.lower()),
                    None,
                )
                if dup_wtx:
                    warnings.append(
                        AIWarning(
                            code="DUPLICATE_TXN_REF",
                            severity="error",
                            field="wallet_topup_draft.reference_no",
                            existing_id=dup_wtx["id"],
                            message=f"Wallet recharge reference '{wref}' already exists on Wallet Txn #{dup_wtx['id']}.",
                        )
                    )

        # 5. Duplicate talati_receipt_no
        if action.remittance_draft:
            if action.remittance_draft.remittance_date:
                entry_dates.add(action.remittance_draft.remittance_date)
            tno = (action.remittance_draft.talati_receipt_no or "").strip()
            if tno:
                dup_rem = next(
                    (r for r in all_remittances if (r.get("talati_receipt_no") or "").strip().lower() == tno.lower()),
                    None,
                )
                if dup_rem:
                    warnings.append(
                        AIWarning(
                            code="DUPLICATE_TALATI_RECEIPT",
                            severity="error",
                            field="remittance_draft.talati_receipt_no",
                            existing_id=dup_rem["id"],
                            message=f"Duplicate Talati Receipt No '{tno}' already exists on Remittance #{dup_rem['id']}.",
                        )
                    )

        # 6. RojmelDayClose lock state check
        for d_str in sorted(entry_dates):
            day_close = self.vce.get_rojmel_day_close(d_str)
            if day_close and day_close.get("is_locked"):
                warnings.append(
                    AIWarning(
                        code="ROJMEL_DAY_LOCKED",
                        severity="error",
                        field="date",
                        existing_id=day_close.get("id"),
                        message=(
                            f"Rojmel for {d_str} is already CLOSED and LOCKED (closed by {day_close.get('closed_by')}). "
                            f"Posting to this date will alter closed cashbook figures."
                        ),
                    )
                )

        return warnings

    # ------------------------------------------------------------------
    # Commit Execution (Dual-DB Service Layer)
    # ------------------------------------------------------------------
    def _execute_single_action(
        self,
        action: AIProposedAction,
        today: str,
        now_time: str,
        *,
        batch_ctx: Optional[Dict[str, Optional[int]]] = None,
    ) -> AICommittedItem:
        person_id: Optional[int] = None
        person_created = False

        if action.citizen_match:
            if action.citizen_match.match_type == "existing" and action.citizen_match.person_id:
                existing_person = self.people.get_by_id(action.citizen_match.person_id)
                person_id = existing_person["id"]
            elif action.citizen_match.match_type == "new":
                if not action.citizen_match.proposed_citizen:
                    raise HTTPException(status_code=400, detail=f"Action {action.action_id}: missing proposed_citizen payload.")
                # Avoid creating duplicate person if an earlier create_person in this batch created the same citizen
                prop = action.citizen_match.proposed_citizen
                if action.action_type != "create_person" and batch_ctx and batch_ctx.get("last_person_id"):
                    prev_p = self.people.get_by_id(batch_ctx["last_person_id"])
                    if prev_p["name"].strip().lower() == prop.name.strip().lower():
                        person_id = prev_p["id"]
                if person_id is None:
                    # Enforce last-4 Aadhaar masking right before persistence
                    if prop.aadhaar_last4 and len(re.sub(r"\D", "", prop.aadhaar_last4)) > 4:
                        prop = prop.model_copy(update={"aadhaar_last4": re.sub(r"\D", "", prop.aadhaar_last4)[-4:]})
                    if prop.notes:
                        prop = prop.model_copy(update={"notes": _redact_aadhaar_numbers(prop.notes)})
                    created_person = self.people.create(prop)
                    person_id = created_person["id"]
                    person_created = True

        if action.action_type == "create_person":
            if not person_id:
                raise HTTPException(status_code=400, detail=f"Action {action.action_id}: valid citizen_match required for create_person.")
            p_rec = self.people.get_by_id(person_id)
            return AICommittedItem(
                action_id=action.action_id,
                action_type=action.action_type,
                person_id=person_id,
                person_created=person_created,
                message=f"{'Created' if person_created else 'Linked'} citizen {p_rec['name']} (#{person_id})",
            )

        if action.action_type in ("create_work_and_payment", "create_work"):
            if not action.work_draft:
                raise HTTPException(status_code=400, detail=f"Action {action.action_id}: missing work_draft.")
            if not person_id:
                person_id = self._ensure_walkin_person_id()
                person_created = False

            wd = action.work_draft
            created_work = self.work.create(
                WorkCreate(
                    person_id=person_id,
                    title=wd.title,
                    description=wd.description,
                    category=wd.category,
                    agreed_amount=wd.agreed_amount,
                    status=wd.status,
                    priority=wd.priority,
                    start_date=wd.start_date or today,
                    notes=wd.notes,
                    service_category=wd.service_category or wd.category,
                    service_name=wd.service_name or wd.title,
                    portal_name=wd.portal_name,
                    token_no=wd.token_no or "",
                    ack_no=wd.ack_no or "",
                    portal_cost=wd.portal_cost,
                    panchayat_share=wd.panchayat_share,
                    vce_commission=wd.vce_commission,
                )
            )
            payment_id: Optional[int] = None
            if action.action_type == "create_work_and_payment" and action.payment_split:
                ps = action.payment_split
                if ps.received_amount > 0:
                    method = "Cash" if ps.payment_method.lower() == "udhar" else ps.payment_method
                    created_pay = self.payments.create(
                        PaymentCreate(
                            person_id=person_id,
                            work_id=created_work["id"],
                            amount=ps.received_amount,
                            payment_method=method,
                            payment_status="received",
                            transaction_reference=ps.transaction_reference,
                            payment_date=ps.payment_date or today,
                            payment_time=ps.payment_time or now_time,
                            notes=ps.notes or f"Smart Copilot entry ({created_work['token_no']})",
                        )
                    )
                    payment_id = created_pay["id"]

            return AICommittedItem(
                action_id=action.action_id,
                action_type=action.action_type,
                person_id=person_id,
                person_created=person_created,
                work_id=created_work["id"],
                token_no=created_work.get("token_no"),
                payment_id=payment_id,
                message=f"Created Token {created_work.get('token_no')} ({format_inr(created_work['agreed_amount'])})",
            )

        if action.action_type == "create_payment":
            if not action.payment_split:
                raise HTTPException(status_code=400, detail=f"Action {action.action_id}: missing payment_split.")
            ps = action.payment_split
            if ps.received_amount > 0:
                amt = ps.received_amount
                method = ps.payment_method if ps.payment_method.lower() != "udhar" else "Cash"
            elif ps.udhar_amount > 0:
                amt = ps.udhar_amount
                method = "Udhar"
            else:
                raise HTTPException(status_code=400, detail=f"Action {action.action_id}: payment amount must be > 0 paise.")

            created_pay = self.payments.create(
                PaymentCreate(
                    person_id=person_id,
                    work_id=action.work_id or (batch_ctx.get("last_work_id") if batch_ctx else None),
                    amount=amt,
                    payment_method=method,
                    payment_status="received",
                    transaction_reference=ps.transaction_reference,
                    payment_date=ps.payment_date or today,
                    payment_time=ps.payment_time or now_time,
                    notes=ps.notes or "Recorded via VCE Smart Copilot",
                )
            )
            return AICommittedItem(
                action_id=action.action_id,
                action_type=action.action_type,
                person_id=created_pay["person_id"],
                person_created=person_created,
                work_id=created_pay.get("work_id"),
                payment_id=created_pay["id"],
                message=f"Recorded {method} payment of {format_inr(amt)}",
            )

        if action.action_type == "create_expense":
            if not action.expense_draft or action.expense_draft.amount <= 0:
                raise HTTPException(status_code=400, detail=f"Action {action.action_id}: valid expense_draft with amount > 0 required.")
            ed = action.expense_draft
            created_exp = self.expenses.create(
                ExpenseCreate(
                    category_id=ed.category_id,
                    title=ed.title,
                    amount=ed.amount,
                    payment_method=ed.payment_method,
                    expense_date=ed.expense_date or today,
                    expense_time=ed.expense_time or now_time,
                    vendor=ed.vendor,
                    work_id=ed.work_id,
                    receipt_ref=ed.receipt_ref,
                    notes=ed.notes,
                )
            )
            return AICommittedItem(
                action_id=action.action_id,
                action_type=action.action_type,
                expense_id=created_exp["id"],
                message=f"Recorded expense '{created_exp['title']}' ({format_inr(created_exp['amount'])})",
            )

        if action.action_type == "wallet_topup":
            if not action.wallet_topup_draft or not action.wallet_topup_draft.wallet_id or action.wallet_topup_draft.amount <= 0:
                raise HTTPException(status_code=400, detail=f"Action {action.action_id}: valid wallet_id and amount > 0 required.")
            wt = action.wallet_topup_draft
            updated_wallet = self.vce.topup_wallet(
                wt.wallet_id,
                WalletTopupRequest(
                    amount=wt.amount,
                    reference_no=wt.reference_no,
                    payment_method=wt.payment_method,
                    notes=wt.notes,
                ),
            )
            return AICommittedItem(
                action_id=action.action_id,
                action_type=action.action_type,
                wallet_id=updated_wallet["id"],
                message=f"Recharged {updated_wallet['portal_name']} by {format_inr(wt.amount)}",
            )

        if action.action_type == "create_dept_order":
            if not action.dept_order_draft:
                raise HTTPException(status_code=400, detail=f"Action {action.action_id}: missing dept_order_draft.")
            do = action.dept_order_draft
            created_order = self.vce.create_dept_order(
                DeptWorkOrderCreate(
                    dept_name=do.dept_name,
                    scheme_name=do.scheme_name,
                    order_ref=do.order_ref,
                    target_units=do.target_units,
                    completed_units=do.completed_units,
                    unit_rate=do.unit_rate,
                    tds_deducted=do.tds_deducted,
                    disallowed_amount=do.disallowed_amount,
                    claim_status=do.claim_status,
                    order_date=do.order_date or today,
                    notes=do.notes,
                )
            )
            return AICommittedItem(
                action_id=action.action_id,
                action_type=action.action_type,
                dept_order_id=created_order["id"],
                message=f"Created Dept Order '{created_order['scheme_name']}' ({format_inr(created_order['total_claim_amount'])})",
            )

        if action.action_type == "update_dept_order":
            if not action.dept_order_draft or not action.dept_order_draft.order_id:
                raise HTTPException(status_code=400, detail=f"Action {action.action_id}: dept_order_draft.order_id is required.")
            do = action.dept_order_draft
            updated_order = self.vce.update_dept_order(
                do.order_id,
                DeptWorkOrderUpdate(
                    completed_units=do.completed_units,
                    unit_rate=do.unit_rate,
                    amount_received=do.amount_received,
                    tds_deducted=do.tds_deducted,
                    disallowed_amount=do.disallowed_amount,
                    claim_status=do.claim_status,
                    disbursement_date=do.disbursement_date,
                    notes=do.notes,
                ),
            )
            return AICommittedItem(
                action_id=action.action_id,
                action_type=action.action_type,
                dept_order_id=updated_order["id"],
                message=f"Updated Dept Order '{updated_order['scheme_name']}' (Received {format_inr(updated_order['amount_received'])})",
            )

        if action.action_type == "create_remittance":
            if not action.remittance_draft or action.remittance_draft.amount <= 0 or not action.remittance_draft.talati_receipt_no.strip():
                raise HTTPException(
                    status_code=400,
                    detail=f"Action {action.action_id}: remittance amount > 0 and talati_receipt_no are required.",
                )
            rm = action.remittance_draft
            created_rem = self.vce.create_remittance(
                PanchayatRemittanceCreate(
                    amount=rm.amount,
                    payment_method=rm.payment_method,
                    remittance_date=rm.remittance_date or today,
                    talati_receipt_no=rm.talati_receipt_no.strip(),
                    period_from=rm.period_from,
                    period_to=rm.period_to,
                    notes=rm.notes,
                )
            )
            return AICommittedItem(
                action_id=action.action_id,
                action_type=action.action_type,
                remittance_id=created_rem["id"],
                message=f"Recorded Panchayat Remittance {format_inr(created_rem['amount'])} (Rcpt: {created_rem['talati_receipt_no']})",
            )

        raise HTTPException(status_code=400, detail=f"Unsupported action_type: {action.action_type}")

    def _ensure_walkin_person_id(self) -> int:
        people = self.people.list_all(query="Walk-in")
        if people:
            return people[0]["id"]
        created = self.people.create(
            PersonCreate(
                name="Walk-in Citizen (સામાન્ય આવક)",
                village="Pali",
                notes="System walk-in citizen for direct receipts and counter services",
            )
        )
        return created["id"]

    # ------------------------------------------------------------------
    # Read-Only Grounded Query Engine (/api/ai/ask)
    # ------------------------------------------------------------------
    def _gather_query_tools(self, question: str, date_context: Optional[str] = None) -> Dict[str, Any]:
        lower = question.lower()
        target_date = date_context or current_date_str()
        tools_used: List[str] = []
        entities: List[AIEntityReference] = []
        highlights: Dict[str, str] = {}
        data: Dict[str, Any] = {"target_date": target_date}

        # Determine relevant preset for dashboard
        preset = "this_month"
        if "today" in lower or "aaje" in lower or "આજે" in lower:
            preset = "today"
        elif "yesterday" in lower or "ગઈકાલે" in lower:
            preset = "yesterday"
        elif "week" in lower:
            preset = "this_week"
        elif "fy" in lower or "year" in lower:
            preset = "this_fy"

        # 1. Always fetch Dashboard KPIs
        dash = self.dashboard.get_dashboard_data(preset=preset)
        tools_used.append(f"DashboardService.get_dashboard_data(preset='{preset}')")
        m = dash.metrics
        data["dashboard_metrics"] = {
            "preset": preset,
            "today_revenue": format_inr(m.today_revenue),
            "today_expenses": format_inr(m.today_expenses),
            "today_profit": format_inr(m.today_profit),
            "today_citizen_cash": format_inr(m.today_citizen_cash),
            "today_citizen_upi": format_inr(m.today_citizen_upi),
            "period_revenue": format_inr(m.period_revenue),
            "period_expenses": format_inr(m.period_expenses),
            "period_profit": format_inr(m.period_profit),
            "net_commission_revenue": format_inr(m.net_commission_revenue),
            "total_pending_udhar": format_inr(m.total_pending_udhar),
            "active_work_count": m.active_work_count,
            "completed_work_count": m.completed_work_count,
            "portal_wallets_balance": format_inr(m.portal_wallets_balance),
            "pending_dept_claims": format_inr(m.pending_dept_claims),
            "panchayat_share_payable": format_inr(m.panchayat_share_payable),
            "total_panchayat_remitted": format_inr(m.total_panchayat_remitted),
        }
        highlights["Today Revenue"] = format_inr(m.today_revenue)
        highlights["Total Udhar Pending"] = format_inr(m.total_pending_udhar)

        # 2. Rojmel
        if any(k in lower for k in ["rojmel", "cash", "closing", "drawer", "bank", "aavak", "javak", "today", "aaje", "રોજમેળ", "આવક", "જાવક"]):
            rojmel = self.vce.get_daily_rojmel(target_date=target_date)
            tools_used.append(f"VceService.get_daily_rojmel(target_date='{target_date}')")
            data["rojmel"] = {
                "date": rojmel.date,
                "is_day_closed": rojmel.is_day_closed,
                "opening_cash": format_inr(rojmel.opening_cash),
                "opening_bank": format_inr(rojmel.opening_bank),
                "today_citizen_cash": format_inr(rojmel.today_citizen_cash),
                "today_citizen_upi": format_inr(rojmel.today_citizen_upi),
                "total_aavak": format_inr(rojmel.total_aavak),
                "total_javak": format_inr(rojmel.total_javak),
                "closing_cash": format_inr(rojmel.closing_cash),
                "closing_bank": format_inr(rojmel.closing_bank),
                "today_udhar_given": format_inr(rojmel.today_udhar_given),
                "today_udhar_recovered": format_inr(rojmel.today_udhar_recovered),
            }
            highlights["Closing Cash"] = format_inr(rojmel.closing_cash)
            entities.append(
                AIEntityReference(
                    entity_type="rojmel",
                    label=f"Daily Rojmel ({rojmel.date})",
                    route="/rojmel",
                    subtitle=f"Aavak {format_inr(rojmel.total_aavak)} • Javak {format_inr(rojmel.total_javak)}",
                    amount_formatted=format_inr(rojmel.closing_cash),
                )
            )

        # 3. Citizens & Udhar
        all_people = self.people.list_all(include_archived=False)
        tools_used.append("PersonService.list_all()")
        udhar_citizens = sorted(
            [p for p in all_people if (p.get("total_pending") or 0) > 0],
            key=lambda p: p.get("total_pending", 0),
            reverse=True,
        )
        matched_people = self._fuzzy_search_people(question, all_people, limit=5)
        data["citizens_with_udhar"] = [
            {
                "id": p["id"],
                "name": p["name"],
                "village": p.get("village"),
                "phone": p.get("phone"),
                "total_pending": format_inr(p.get("total_pending", 0)),
                "total_pending_paise": p.get("total_pending", 0),
            }
            for p in udhar_citizens[:15]
        ]
        data["matched_citizens"] = [
            {
                "id": p["id"],
                "name": p["name"],
                "village": p.get("village"),
                "phone": p.get("phone"),
                "work_count": p.get("work_count", 0),
                "total_agreed": format_inr(p.get("total_agreed", 0)),
                "total_received": format_inr(p.get("total_received", 0)),
                "total_pending": format_inr(p.get("total_pending", 0)),
            }
            for p in matched_people
        ]
        for p in (matched_people or udhar_citizens[:5]):
            entities.append(
                AIEntityReference(
                    entity_type="citizen",
                    id=p["id"],
                    label=p["name"],
                    route="/citizens",
                    subtitle=f"{p.get('village') or 'Pali'} • Pending Udhar",
                    amount_formatted=format_inr(p.get("total_pending", 0)),
                )
            )

        # 4. Work Applications / Tokens
        all_work = self.work.list_all(include_archived=False)
        tools_used.append("WorkService.list_all()")
        token_match = re.search(r"TK-\d{8}-\d{4}", question, re.IGNORECASE)
        filtered_work = all_work
        if token_match:
            tk = token_match.group(0).upper()
            filtered_work = [w for w in all_work if (w.get("token_no") or "").upper() == tk]
        elif matched_people:
            mp_ids = {p["id"] for p in matched_people}
            person_works = [w for w in all_work if w["person_id"] in mp_ids]
            if person_works:
                filtered_work = person_works
        data["work_items"] = [
            {
                "id": w["id"],
                "token_no": w.get("token_no"),
                "title": w["title"],
                "person_name": w.get("person_name"),
                "status": w["status"],
                "agreed_amount": format_inr(w.get("agreed_amount", 0)),
                "received_amount": format_inr(w.get("received_amount", 0)),
                "pending_amount": format_inr(w.get("pending_amount", 0)),
            }
            for w in filtered_work[:15]
        ]
        if any(k in lower for k in ["token", "work", "application", "service", "status", "tk-", "pending", "અરજી"]):
            for w in filtered_work[:5]:
                work_ref = w.get("token_no") or f"#{w['id']}"
                entities.append(
                    AIEntityReference(
                        entity_type="work",
                        id=w["id"],
                        label=f"{work_ref} — {w['title']}",
                        route="/work",
                        subtitle=f"{w.get('person_name') or ''} • {w['status']}",
                        amount_formatted=format_inr(w.get("agreed_amount", 0)),
                    )
                )

        # 5. Portal Wallets
        if any(k in lower for k in ["wallet", "portal", "anyror", "digital gujarat", "low balance", "float"]):
            wallets = self.vce.get_wallets()
            tools_used.append("VceService.get_wallets()")
            data["portal_wallets"] = [
                {
                    "id": w["id"],
                    "portal_name": w["portal_name"],
                    "current_balance": format_inr(w["current_balance"]),
                    "is_low_balance": w["is_low_balance"],
                }
                for w in wallets
            ]
            for w in wallets:
                entities.append(
                    AIEntityReference(
                        entity_type="wallet",
                        id=w["id"],
                        label=w["portal_name"],
                        route="/settings",
                        subtitle="Low balance alert" if w["is_low_balance"] else "Active portal wallet",
                        amount_formatted=format_inr(w["current_balance"]),
                    )
                )

        # 6. Dept Orders & Panchayat Remittances
        if any(k in lower for k in ["dept", "department", "20", "order", "claim", "survey", "tds"]):
            orders = self.vce.get_dept_orders()
            tools_used.append("VceService.get_dept_orders()")
            data["dept_work_orders"] = [
                {
                    "id": o["id"],
                    "dept_name": o["dept_name"],
                    "scheme_name": o["scheme_name"],
                    "completed_units": o["completed_units"],
                    "unit_rate": format_inr(o["unit_rate"]),
                    "total_claim_amount": format_inr(o["total_claim_amount"]),
                    "pending_claim_amount": format_inr(o["pending_claim_amount"]),
                    "claim_status": o["claim_status"],
                }
                for o in orders[:10]
            ]

        if any(k in lower for k in ["panchayat", "remittance", "talati", "royalty", "share"]):
            remittances = self.vce.get_remittances(limit=20)
            tools_used.append("VceService.get_remittances()")
            data["panchayat_remittances"] = [
                {
                    "id": r["id"],
                    "amount": format_inr(r["amount"]),
                    "remittance_date": r["remittance_date"],
                    "talati_receipt_no": r["talati_receipt_no"],
                    "payment_method": r["payment_method"],
                }
                for r in remittances[:10]
            ]

        # 7. Payments & Expenses if mentioned
        if any(k in lower for k in ["payment", "upi", "cash", "expense", "kharch", "spent", "vendor", "transaction"]):
            pays = self.payments.list_all()[:15]
            exps = self.expenses.list_all()[:15]
            tools_used.extend(["PaymentService.list_all()", "ExpenseService.list_all()"])
            data["recent_payments"] = [
                {
                    "id": p["id"],
                    "person_name": p.get("person_name"),
                    "amount": format_inr(p["amount"]),
                    "payment_method": p["payment_method"],
                    "payment_date": p["payment_date"],
                    "transaction_reference": p.get("transaction_reference"),
                }
                for p in pays
            ]
            data["recent_expenses"] = [
                {
                    "id": e["id"],
                    "title": e["title"],
                    "amount": format_inr(e["amount"]),
                    "payment_method": e["payment_method"],
                    "expense_date": e["expense_date"],
                }
                for e in exps
            ]

        # 8. Unified Search fallback if specific keyword
        if len(question.split()) <= 5 and not matched_people and not token_match:
            search_res = self.search.unified_search(query=question)
            if search_res["total_matches"] > 0:
                tools_used.append("SearchService.unified_search()")
                data["search_matches"] = search_res["results"]

        return {
            "tools_used": tools_used,
            "entities": entities,
            "highlights": highlights,
            "data": data,
        }

    @staticmethod
    def _deterministic_ask_summary(question: str, data: Dict[str, Any]) -> str:
        lower = (question or "").lower()
        lines: List[str] = []

        if "udhar" in lower or "pending" in lower or "baki" in lower or "બાકી" in lower:
            udhar_list = data.get("citizens_with_udhar") or []
            total_udhar = (data.get("dashboard_metrics") or {}).get("total_pending_udhar", "₹0.00")
            lines.append(f"Total pending Udhar across all citizens: {total_udhar}.")
            if udhar_list:
                lines.append("Top Udhar balances:")
                for c in udhar_list[:5]:
                    lines.append(f"• {c['name']} (#{c['id']}, {c.get('village') or 'Pali'}): {c['total_pending']}")
            else:
                lines.append("No citizens currently have pending Udhar balances.")

        if "rojmel" in lower or "closing" in lower or "cash" in lower or "રોજમેળ" in lower:
            r = data.get("rojmel")
            if r:
                lines.append(
                    f"Rojmel for {r['date']} ({'Closed & Locked' if r['is_day_closed'] else 'Open'}): "
                    f"Aavak {r['total_aavak']} (Cash {r['today_citizen_cash']}, UPI {r['today_citizen_upi']}), "
                    f"Javak {r['total_javak']}, Closing Cash {r['closing_cash']}, Closing Bank {r['closing_bank']}."
                )

        if "wallet" in lower or "portal" in lower:
            wallets = data.get("portal_wallets") or []
            if wallets:
                lines.append("Portal Wallets:")
                for w in wallets:
                    flag = " [LOW]" if w["is_low_balance"] else ""
                    lines.append(f"• {w['portal_name']}: {w['current_balance']}{flag}")

        if "dept" in lower or "claim" in lower or "20" in lower:
            orders = data.get("dept_work_orders") or []
            if orders:
                lines.append("Department Work Orders:")
                for o in orders[:5]:
                    lines.append(f"• {o['dept_name']} — {o['scheme_name']}: Claim {o['total_claim_amount']}, Pending {o['pending_claim_amount']} ({o['claim_status']})")

        if "panchayat" in lower or "remit" in lower or "talati" in lower:
            m = data.get("dashboard_metrics") or {}
            lines.append(
                f"Gram Panchayat Share Payable: {m.get('panchayat_share_payable', '₹0.00')} | "
                f"Total Remitted: {m.get('total_panchayat_remitted', '₹0.00')}."
            )

        if not lines:
            m = data.get("dashboard_metrics") or {}
            lines.append(
                f"Center Summary ({m.get('preset', 'this_month')}): "
                f"Today Revenue {m.get('today_revenue', '₹0.00')}, Today Expenses {m.get('today_expenses', '₹0.00')}, "
                f"Period Revenue {m.get('period_revenue', '₹0.00')}, Net Commission {m.get('net_commission_revenue', '₹0.00')}, "
                f"Pending Udhar {m.get('total_pending_udhar', '₹0.00')}, Active Applications {m.get('active_work_count', 0)}."
            )
            matched = data.get("matched_citizens") or []
            if matched:
                c = matched[0]
                lines.append(
                    f"Matched Citizen {c['name']} (#{c['id']}): Agreed {c['total_agreed']}, Received {c['total_received']}, Pending Udhar {c['total_pending']}."
                )

        return "\n".join(lines)
