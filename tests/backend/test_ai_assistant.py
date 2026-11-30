"""Comprehensive test suite for VCE Smart Copilot (Multimodal AI Transaction & Query Assistant)."""
from datetime import date
from fastapi.testclient import TestClient

from backend.api import ai as ai_api_module


def test_parse_mixed_gujarati_english_and_hitl_gate(client: TestClient, monkeypatch):
    """(a) Mixed Gujarati/English text parses into WorkCreate + PaymentCreate preview without writing to DB."""
    p_res = client.post(
        "/api/people",
        json={"name": "Rameshbhai Patel", "phone": "9825012345", "village": "Pali"},
    )
    assert p_res.status_code == 201
    person_id = p_res.json()["id"]

    # Mock LLM output (as Gemini/OpenAI would return from mixed Gujarati/English input)
    def fake_llm_parse(text, files, context_snapshot):
        assert "રમેશભાઈ" in text or "Income" in text
        assert len(context_snapshot["services_catalog"]) >= 10
        return {
            "mode_resolved": "entry",
            "confidence": 0.94,
            "summary": "Income Certificate application for Rameshbhai Patel (₹50 Cash).",
            "actions": [
                {
                    "action_type": "create_work_and_payment",
                    "label": "Income Certificate — Rameshbhai Patel",
                    "confidence": 0.94,
                    "citizen": {"name": "Rameshbhai Patel", "village": "Pali"},
                    "service_id": "dg-income",
                    "work": {
                        "title": "Income Certificate",
                        "service_name": "Income Certificate",
                        "portal_name": "Digital Gujarat",
                        "agreed_amount": 5000,
                        "status": "Received",
                    },
                    "payment": {
                        "total_amount": 5000,
                        "received_amount": 5000,
                        "udhar_amount": 0,
                        "payment_method": "Cash",
                    },
                }
            ],
        }

    monkeypatch.setattr(ai_api_module.service, "_invoke_llm_parse", fake_llm_parse)

    before_work = client.get("/api/work").json()
    before_payments = client.get("/api/payments").json()

    resp = client.post(
        "/api/ai/parse-input",
        data={
            "text": "રમેશભાઈ પટેલ (Rameshbhai Patel) માટે આવકનો દાખલો Income Certificate ₹50 cash આપ્યા",
            "mode": "entry",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["mode_resolved"] == "entry"
    assert len(body["actions"]) == 1

    action = body["actions"][0]
    # Strict HITL invariant: never pre-confirmed, never writes on parse
    assert action["confirmed"] is False
    assert action["citizen_match"]["match_type"] == "existing"
    assert action["citizen_match"]["person_id"] == person_id
    assert action["service_match"]["service_id"] == "dg-income"
    assert action["service_match"]["standard_fee"] == 5000
    assert action["service_match"]["portal_cost"] == 2000
    assert action["service_match"]["panchayat_share"] == 500
    assert action["service_match"]["vce_commission"] == 2500
    assert action["work_draft"]["agreed_amount"] == 5000
    assert action["payment_split"]["received_amount"] == 5000
    assert action["payment_split"]["udhar_amount"] == 0

    # Verify DB untouched prior to /commit
    assert client.get("/api/work").json() == before_work
    assert client.get("/api/payments").json() == before_payments


def test_partial_cash_and_udhar_split_integer_paise_commit(client: TestClient, monkeypatch):
    """(b) Partial cash + Udhar split maintains exact integer paise accuracy across parse & commit."""
    p_res = client.post(
        "/api/people",
        json={"name": "Maheshbhai Solanki", "phone": "9898077777", "village": "Pali"},
    )
    person_id = p_res.json()["id"]

    def fake_llm_parse(text, files, context_snapshot):
        return {
            "mode_resolved": "entry",
            "confidence": 0.91,
            "summary": "Income Certificate ₹50: ₹20 Cash received, ₹30 Udhar.",
            "actions": [
                {
                    "action_type": "create_work_and_payment",
                    "label": "Income Certificate (₹20 Cash + ₹30 Udhar)",
                    "confidence": 0.91,
                    "citizen": {"name": "Maheshbhai Solanki"},
                    "service_id": "dg-income",
                    "work": {"title": "Income Certificate", "agreed_amount": 5000},
                    "payment": {
                        "total_amount": 5000,
                        "received_amount": 2000,
                        "udhar_amount": 3000,
                        "payment_method": "Cash",
                    },
                }
            ],
        }

    monkeypatch.setattr(ai_api_module.service, "_invoke_llm_parse", fake_llm_parse)

    parse_resp = client.post(
        "/api/ai/parse-input",
        data={"text": "Maheshbhai Solanki Income Certificate ₹50 mathi ₹20 cash, ₹30 baki", "mode": "entry"},
    )
    assert parse_resp.status_code == 200
    preview_action = parse_resp.json()["actions"][0]
    assert preview_action["payment_split"]["total_amount"] == 5000
    assert preview_action["payment_split"]["received_amount"] == 2000
    assert preview_action["payment_split"]["udhar_amount"] == 3000
    assert isinstance(preview_action["payment_split"]["received_amount"], int)

    # Approve and commit
    preview_action["confirmed"] = True
    commit_resp = client.post(
        "/api/ai/commit",
        json={"confirm_commit": True, "acknowledge_warnings": False, "actions": [preview_action]},
    )
    assert commit_resp.status_code == 201
    commit_data = commit_resp.json()
    assert commit_data["success"] is True
    assert commit_data["committed_count"] == 1
    item = commit_data["items"][0]
    assert item["token_no"].startswith("TK-")
    assert item["work_id"] is not None
    assert item["payment_id"] is not None

    # Verify integer paise ledger state
    work_item = client.get(f"/api/work/{item['work_id']}").json()
    assert work_item["agreed_amount"] == 5000
    assert work_item["received_amount"] == 2000
    assert work_item["pending_amount"] == 3000

    citizen = client.get(f"/api/people/{person_id}").json()
    assert citizen["total_agreed"] == 5000
    assert citizen["total_received"] == 2000
    assert citizen["total_pending"] == 3000


def test_duplicate_txn_ref_and_rojmel_lock_detection(client: TestClient, monkeypatch):
    """(c) Duplicate transaction_reference and locked RojmelDayClose dates raise error warnings & block unacknowledged commit."""
    p_res = client.post("/api/people", json={"name": "Kantibhai Parmar", "phone": "9900112233"})
    person_id = p_res.json()["id"]
    today_str = date.today().strftime("%Y-%m-%d")

    # Seed existing payment with transaction_reference
    pay_res = client.post(
        "/api/payments",
        json={
            "person_id": person_id,
            "amount": 2500,
            "payment_method": "UPI",
            "payment_status": "received",
            "transaction_reference": "UTR-4129901182",
            "payment_date": today_str,
            "payment_time": "10:15:00",
        },
    )
    assert pay_res.status_code == 201

    # Lock a past Rojmel date
    locked_date = "2026-09-18"
    close_res = client.post(
        "/api/vce/rojmel/close-day",
        json={
            "close_date": locked_date,
            "physical_cash_total": 0,
            "denominations_json": "{}",
            "closed_by": "VCE Operator",
        },
    )
    assert close_res.status_code == 200

    def fake_llm_parse(text, files, context_snapshot):
        # Verify multimodal image bytes reached the parser
        assert len(files) == 1
        assert files[0]["mime_type"] == "image/png"
        return {
            "mode_resolved": "entry",
            "confidence": 0.89,
            "summary": "UPI payment from Kantibhai on locked date with existing UTR.",
            "actions": [
                {
                    "action_type": "create_payment",
                    "label": "UPI Receipt",
                    "citizen": {"person_id": person_id, "name": "Kantibhai Parmar"},
                    "payment": {
                        "total_amount": 2500,
                        "received_amount": 2500,
                        "udhar_amount": 0,
                        "payment_method": "UPI",
                        "transaction_reference": "UTR-4129901182",
                        "payment_date": locked_date,
                    },
                }
            ],
        }

    monkeypatch.setattr(ai_api_module.service, "_invoke_llm_parse", fake_llm_parse)

    # Upload a mock PNG screenshot alongside text
    png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
    parse_resp = client.post(
        "/api/ai/parse-input",
        data={"text": "GPay screenshot ₹25", "mode": "entry"},
        files=[("images", ("gpay.png", png_bytes, "image/png"))],
    )
    assert parse_resp.status_code == 200
    action = parse_resp.json()["actions"][0]
    codes = {w["code"] for w in action["warnings"]}
    assert "DUPLICATE_TXN_REF" in codes
    assert "ROJMEL_DAY_LOCKED" in codes

    # Unacknowledged commit must be rejected with 409 Conflict
    action["confirmed"] = True
    conflict_resp = client.post(
        "/api/ai/commit",
        json={"confirm_commit": True, "acknowledge_warnings": False, "actions": [action]},
    )
    assert conflict_resp.status_code == 409


def test_read_only_query_grounding(client: TestClient):
    """(d) Read-only /api/ai/ask grounds answers in real DB totals & clickable entity links."""
    p_res = client.post("/api/people", json={"name": "Sureshbhai Gohil", "village": "Pali"})
    person_id = p_res.json()["id"]

    # Create a ₹70 service on Udhar (₹0 paid -> ₹7000 paise Udhar)
    w_res = client.post(
        "/api/work",
        json={
            "person_id": person_id,
            "title": "New Ration Card Application",
            "category": "Civil Supplies & Ration Card",
            "agreed_amount": 7000,
            "status": "Received",
        },
    )
    assert w_res.status_code == 201

    ask_resp = client.post(
        "/api/ai/ask",
        json={"question": "Who has pending Udhar balances right now?"},
    )
    assert ask_resp.status_code == 200
    data = ask_resp.json()
    assert "Sureshbhai Gohil" in data["answer"]
    assert "₹70.00" in data["answer"]
    assert len(data["tools_used"]) >= 2
    assert any(
        e["entity_type"] == "citizen" and e["id"] == person_id and e["route"] == "/citizens"
        for e in data["entities"]
    )


def test_reject_malformed_and_unconfirmed_commits(client: TestClient):
    """(e) Rejects confirm_commit=False, action.confirmed=False, and float paise amounts."""
    base_action = {
        "action_id": "act-test-1",
        "action_type": "create_expense",
        "label": "Paper Rim",
        "confirmed": False,
        "confidence": 0.9,
        "expense_draft": {
            "title": "A4 Paper Rim",
            "amount": 25000,
            "payment_method": "Cash",
            "expense_date": date.today().strftime("%Y-%m-%d"),
            "expense_time": "11:00:00",
        },
        "missing_fields": [],
        "warnings": [],
    }

    # 1. confirm_commit=False must fail with 400
    r1 = client.post(
        "/api/ai/commit",
        json={"confirm_commit": False, "actions": [{**base_action, "confirmed": True}]},
    )
    assert r1.status_code == 400

    # 2. action.confirmed=False must fail with 400
    r2 = client.post(
        "/api/ai/commit",
        json={"confirm_commit": True, "actions": [base_action]},
    )
    assert r2.status_code == 400

    # 3. Float amount in paise must be rejected with 422
    float_action = {
        **base_action,
        "confirmed": True,
        "expense_draft": {
            **base_action["expense_draft"],
            "amount": 250.5,
        },
    }
    r3 = client.post(
        "/api/ai/commit",
        json={"confirm_commit": True, "actions": [float_action]},
    )
    assert r3.status_code == 422


def test_mongo_dual_db_ai_parity(monkeypatch):
    """(f) Verify AI parse, duplicate detection, commit, and read-only ask work identically on MongoDB backend."""
    from backend.core.config import settings
    from backend.database import connection as db_conn
    from backend.database.mongo_schema import init_mongo
    from backend.main import app
    from tests.mongo_double import InMemoryMongoClient

    mongo_client = InMemoryMongoClient()
    old_client = db_conn._mongo_client
    old_uri = settings.MONGODB_URI
    old_backend = settings.DB_BACKEND
    old_db_name = settings.MONGODB_DB_NAME
    old_req_auth = settings.REQUIRE_AUTH

    db_conn._mongo_client = mongo_client
    settings.MONGODB_URI = "mongodb://localhost:27017/vce_ai_test"
    settings.DB_BACKEND = "mongodb"
    settings.MONGODB_DB_NAME = "vce_ai_test"
    settings.REQUIRE_AUTH = False

    try:
        db = mongo_client["vce_ai_test"]
        init_mongo(db)

        with TestClient(app) as tc:
            p_res = tc.post(
                "/api/people",
                json={"name": "Bhaveshbhai Desai", "phone": "9725011223", "village": "Pali"},
            )
            assert p_res.status_code == 201
            person_id = p_res.json()["id"]

            def fake_llm_parse(text, files, context_snapshot):
                return {
                    "mode_resolved": "entry",
                    "confidence": 0.92,
                    "summary": "AnyRoR 7/12 for Bhaveshbhai (₹15 Cash + ₹10 Udhar).",
                    "actions": [
                        {
                            "action_type": "create_work_and_payment",
                            "label": "7/12 Land Extract — Bhaveshbhai Desai",
                            "confidence": 0.92,
                            "citizen": {"name": "Bhaveshbhai Desai"},
                            "service_id": "anyror-7-12",
                            "work": {"title": "7/12 & 8-A Land Record Copy", "agreed_amount": 2500},
                            "payment": {
                                "total_amount": 2500,
                                "received_amount": 1500,
                                "udhar_amount": 1000,
                                "payment_method": "UPI",
                                "transaction_reference": "MONGO-UTR-7711",
                            },
                        }
                    ],
                }

            monkeypatch.setattr(ai_api_module.service, "_invoke_llm_parse", fake_llm_parse)

            parse_res = tc.post(
                "/api/ai/parse-input",
                data={"text": "Bhaveshbhai Desai 7/12 copy ₹15 UPI UTR MONGO-UTR-7711, ₹10 baki", "mode": "entry"},
            )
            assert parse_res.status_code == 200
            action = parse_res.json()["actions"][0]
            assert action["confirmed"] is False
            assert action["citizen_match"]["person_id"] == person_id

            action["confirmed"] = True
            commit_res = tc.post(
                "/api/ai/commit",
                json={"confirm_commit": True, "acknowledge_warnings": False, "actions": [action]},
            )
            assert commit_res.status_code == 201
            committed = commit_res.json()["items"][0]
            assert committed["token_no"].startswith("TK-")

            # Verify Mongo duplicate transaction_reference detection on re-parse
            reparse = tc.post(
                "/api/ai/parse-input",
                data={"text": "Bhaveshbhai 7/12 UTR MONGO-UTR-7711", "mode": "entry"},
            )
            assert reparse.status_code == 200
            warn_codes = {w["code"] for w in reparse.json()["actions"][0]["warnings"]}
            assert "DUPLICATE_TXN_REF" in warn_codes

            # Verify Mongo read-only ask grounding
            ask_res = tc.post("/api/ai/ask", json={"question": "Show Udhar pending for Bhaveshbhai"})
            assert ask_res.status_code == 200
            ask_body = ask_res.json()
            assert "Bhaveshbhai Desai" in ask_body["answer"]
            assert "₹10.00" in ask_body["answer"]
    finally:
        db_conn._mongo_client = old_client
        settings.MONGODB_URI = old_uri
        settings.DB_BACKEND = old_backend
        settings.MONGODB_DB_NAME = old_db_name
        settings.REQUIRE_AUTH = old_req_auth


def test_deterministic_gujlish_split_fallback(client: TestClient, monkeypatch):
    """(g) Verify offline deterministic fallback accurately extracts name + ₹20 cash / ₹30 baki split."""
    from backend.core.config import settings

    monkeypatch.setattr(settings, "AI_PROVIDER", "mock")
    resp = client.post(
        "/api/ai/parse-input",
        data={
            "text": "Rameshbhai Patel Income Certificate ₹50 mathi ₹20 cash aapya, ₹30 baki",
            "mode": "entry",
        },
    )
    assert resp.status_code == 200
    action = resp.json()["actions"][0]
    assert action["citizen_match"]["match_type"] == "new"
    assert action["citizen_match"]["proposed_citizen"]["name"] == "Rameshbhai Patel"
    assert action["service_match"]["service_id"] == "dg-income"
    assert action["work_draft"]["agreed_amount"] == 5000
    assert action["payment_split"]["total_amount"] == 5000
    assert action["payment_split"]["received_amount"] == 2000
    assert action["payment_split"]["udhar_amount"] == 3000
    assert action["payment_split"]["payment_method"] == "Cash"


def test_prompt2_schema_aadhaar_pii_guardrail_and_chaining(client: TestClient, monkeypatch):
    """(h) Prompt 2 strict JSON format, Aadhaar last-4 PII masking, create_person chaining & update_dept_order."""
    # Seed a dept work order to test update_dept_order
    do_res = client.post(
        "/api/vce/dept-orders",
        json={
            "dept_name": "Revenue Dept",
            "scheme_name": "Digital Survey",
            "order_ref": "ORD-2026-01",
            "target_units": 50,
            "completed_units": 50,
            "unit_rate": 2000,
        },
    )
    assert do_res.status_code == 201
    order_id = do_res.json()["id"]

    def fake_prompt2_llm(text, files, context_snapshot):
        # Verify live_context structure Prompt 2 relies on
        assert "current_date_ist" in context_snapshot
        assert "citizens" in context_snapshot
        assert "open_work" in context_snapshot
        assert "wallets" in context_snapshot
        assert "locked_rojmel_dates" in context_snapshot

        return {
            "intent": "multi_entry",
            "summary": "New farmer Kishorbhai (Aadhaar 4321 8765 9012) Income Cert ₹50 (₹20 Cash, ₹30 Udhar) + Dept disbursement.",
            "confidence": 0.95,
            "requires_confirmation": True,
            "extracted_text": "Aadhaar: 4321 8765 9012 | Income Cert ₹50",
            "citizen_resolution": {
                "status": "new_citizen_proposed",
                "matched_person_id": None,
                "candidates": [],
            },
            "actions": [
                {
                    "action_type": "create_person",
                    "payload": {
                        "name": "Kishorbhai Jadeja",
                        "village": "Pali",
                        "aadhaar": "4321 8765 9012",
                        "citizen_type": "Farmer",
                        "notes": "Verified Aadhaar 4321 8765 9012",
                    },
                    "reasoning": "New farmer from Pali; Aadhaar 4321 8765 9012 masked.",
                },
                {
                    "action_type": "create_work",
                    "service_id": "dg-income",
                    "payload": {
                        "title": "Income Certificate",
                        "agreed_amount": 5000,
                    },
                    "display_rupees": "₹50.00",
                    "reasoning": "Matched Income Certificate from catalog.",
                },
                {
                    "action_type": "create_payment",
                    "payload": {
                        "amount": 2000,
                        "payment_method": "Cash",
                        "payment_status": "received",
                    },
                    "display_rupees": "₹20.00",
                    "reasoning": "₹20 cash received now; ₹30 stays Udhar.",
                },
                {
                    "action_type": "update_dept_order",
                    "payload": {
                        "order_id": order_id,
                        "amount_received": 98000,
                        "tds_deducted": 2000,
                        "claim_status": "Disbursed",
                    },
                    "display_rupees": "₹980.00",
                    "reasoning": "Govt TDO disbursement ₹980 + ₹20 TDS.",
                },
            ],
            "warnings": [],
            "clarification_questions": [],
        }

    monkeypatch.setattr(ai_api_module.service, "_invoke_llm_parse", fake_prompt2_llm)

    parse_resp = client.post(
        "/api/ai/parse-input",
        data={"text": "Kishorbhai Jadeja Aadhaar 4321 8765 9012 Income cert ₹20 cash ₹30 baki", "mode": "entry"},
    )
    assert parse_resp.status_code == 200
    parsed = parse_resp.json()
    assert parsed["intent"] == "multi_entry"
    # Full 12-digit Aadhaar MUST NEVER be echoed in summary, extracted_text, reasoning, or notes
    assert "4321 8765 9012" not in parsed["summary"]
    assert "4321 8765 9012" not in (parsed["extracted_text"] or "")
    assert "XXXX-XXXX-9012" in parsed["summary"]

    actions = parsed["actions"]
    assert len(actions) == 4
    assert actions[0]["action_type"] == "create_person"
    assert actions[0]["citizen_match"]["proposed_citizen"]["aadhaar_last4"] == "9012"
    assert "4321 8765 9012" not in (actions[0]["citizen_match"]["proposed_citizen"]["notes"] or "")
    assert "4321 8765 9012" not in (actions[0]["reasoning"] or "")

    # Confirm all 4 chained actions and commit
    for a in actions:
        a["confirmed"] = True
    commit_resp = client.post(
        "/api/ai/commit",
        json={"confirm_commit": True, "acknowledge_warnings": False, "actions": actions},
    )
    assert commit_resp.status_code == 201
    items = commit_resp.json()["items"]
    assert len(items) == 4
    created_pid = items[0]["person_id"]
    assert items[1]["person_id"] == created_pid
    assert items[1]["token_no"].startswith("TK-")
    assert items[2]["person_id"] == created_pid
    assert items[2]["work_id"] == items[1]["work_id"]

    # Verify Kishorbhai's balance: ₹50 agreed, ₹20 cash received, ₹30 Udhar pending, aadhaar_last4 == '9012'
    citizen = client.get(f"/api/people/{created_pid}").json()
    assert citizen["aadhaar_last4"] == "9012"
    assert citizen["total_agreed"] == 5000
    assert citizen["total_received"] == 2000
    assert citizen["total_pending"] == 3000

    # Verify dept order updated cleanly
    orders = client.get("/api/vce/dept-orders").json()
    updated_do = next(o for o in orders if o["id"] == order_id)
    assert updated_do["amount_received"] == 98000
    assert updated_do["tds_deducted"] == 2000
    assert updated_do["pending_claim_amount"] == 0
