"""Service for financial reporting, summaries, and file export formatting."""
from typing import Any, Dict, List, Optional
from backend.database.connection import get_db, get_mongo_db, is_mongodb
from backend.database.models import format_utc_iso
from backend.utils.dates import get_date_range
from backend.utils.exports import generate_csv, generate_excel, generate_pdf
from backend.utils.money import format_inr, paise_to_rupees


class ReportService:
    def __init__(self, db_path: str = None):
        self.db_path = db_path

    def _use_mongo(self) -> bool:
        return self.db_path is None and is_mongodb()

    @staticmethod
    def _date_flt(field: str, start_d: Optional[str], end_d: Optional[str]) -> Dict[str, Any]:
        rng: Dict[str, Any] = {}
        if start_d:
            rng["$gte"] = start_d
        if end_d:
            rng["$lte"] = end_d
        return {field: rng} if rng else {}

    @staticmethod
    def _is_wallet_cash_tx(tx: Dict[str, Any]) -> bool:
        pm = (tx.get("paymentMethod") or "").lower()
        notes = (tx.get("notes") or "").lower()
        return pm == "cash" or "[cash]" in notes or "cash" in notes

    def _get_financial_report_mongo(
        self, report_type: str, start_d: Optional[str], end_d: Optional[str]
    ) -> Dict[str, Any]:
        db = get_mongo_db()
        pay_date_flt = self._date_flt("paymentDate", start_d, end_d)
        exp_date_flt = self._date_flt("expenseDate", start_d, end_d)

        if report_type == "revenue":
            flt = {"paymentStatus": "received", "paymentMethodLower": {"$ne": "udhar"}, **pay_date_flt}
            docs = list(db.payments.find(flt).sort([("paymentDate", -1), ("paymentTime", -1)]))
            rows = [
                {
                    "payment_date": d["paymentDate"],
                    "payment_time": d["paymentTime"],
                    "person_name": d.get("personName"),
                    "work_title": d.get("workTitle"),
                    "payment_method": d["paymentMethod"],
                    "amount": int(d["amount"]),
                    "transaction_reference": d.get("transactionReference"),
                    "notes": d.get("notes"),
                }
                for d in docs
            ]
            return {
                "report_type": report_type,
                "title": "Revenue Report",
                "start_date": start_d,
                "end_date": end_d,
                "total_amount": sum(r["amount"] for r in rows),
                "count": len(rows),
                "rows": rows,
            }

        if report_type == "expense":
            flt = {"isArchived": False, **exp_date_flt}
            docs = list(db.expenses.find(flt).sort([("expenseDate", -1), ("expenseTime", -1)]))
            rows = [
                {
                    "expense_date": d["expenseDate"],
                    "expense_time": d["expenseTime"],
                    "category_name": d.get("categoryName"),
                    "title": d["title"],
                    "vendor": d.get("vendor"),
                    "amount": int(d["amount"]),
                    "payment_method": d["paymentMethod"],
                    "work_title": d.get("workTitle"),
                    "notes": d.get("notes"),
                }
                for d in docs
            ]
            return {
                "report_type": report_type,
                "title": "Expense Report",
                "start_date": start_d,
                "end_date": end_d,
                "total_amount": sum(r["amount"] for r in rows),
                "count": len(rows),
                "rows": rows,
            }

        if report_type == "person_wise":
            people = list(db.people.find({"isArchived": False}))
            cancelled = ["Cancelled", "Cancelled / Rejected"]
            w_map = {
                r["_id"]: r
                for r in db.work.aggregate(
                    [
                        {"$match": {"isArchived": False}},
                        {
                            "$group": {
                                "_id": "$personId",
                                "work_count": {"$sum": 1},
                                "work_agreed": {
                                    "$sum": {"$cond": [{"$not": [{"$in": ["$status", cancelled]}]}, "$agreedAmount", 0]}
                                },
                            }
                        },
                    ]
                )
            }
            p_map = {
                r["_id"]: r
                for r in db.payments.aggregate(
                    [
                        {
                            "$group": {
                                "_id": "$personId",
                                "total_received": {
                                    "$sum": {
                                        "$cond": [
                                            {
                                                "$and": [
                                                    {"$eq": ["$paymentStatus", "received"]},
                                                    {"$ne": ["$paymentMethodLower", "udhar"]},
                                                ]
                                            },
                                            "$amount",
                                            0,
                                        ]
                                    }
                                },
                                "direct_udhar": {
                                    "$sum": {
                                        "$cond": [
                                            {
                                                "$and": [
                                                    {"$eq": ["$paymentMethodLower", "udhar"]},
                                                    {"$eq": ["$workId", None]},
                                                ]
                                            },
                                            "$amount",
                                            0,
                                        ]
                                    }
                                },
                                "direct_received": {
                                    "$sum": {
                                        "$cond": [
                                            {
                                                "$and": [
                                                    {"$eq": ["$paymentStatus", "received"]},
                                                    {"$ne": ["$paymentMethodLower", "udhar"]},
                                                    {"$eq": ["$workId", None]},
                                                ]
                                            },
                                            "$amount",
                                            0,
                                        ]
                                    }
                                },
                            }
                        }
                    ]
                )
            }
            rows = []
            for p in people:
                pid = p["id"]
                wr = w_map.get(pid, {})
                pr = p_map.get(pid, {})
                work_agreed = int(wr.get("work_agreed") or 0)
                total_received = int(pr.get("total_received") or 0)
                direct_udhar = int(pr.get("direct_udhar") or 0)
                direct_received = int(pr.get("direct_received") or 0)
                total_agreed = work_agreed + direct_udhar + direct_received
                work_pending = max(0, work_agreed - (total_received - direct_received))
                rows.append(
                    {
                        "id": pid,
                        "name": p["name"],
                        "phone": p.get("phone"),
                        "company": p.get("company"),
                        "work_count": int(wr.get("work_count") or 0),
                        "total_received": total_received,
                        "total_agreed": total_agreed,
                        "total_pending": work_pending + direct_udhar,
                    }
                )
            rows.sort(key=lambda r: r["total_agreed"], reverse=True)
            return {
                "report_type": report_type,
                "title": "Person-Wise Financial Summary",
                "start_date": start_d,
                "end_date": end_d,
                "count": len(rows),
                "rows": rows,
            }

        if report_type in ("work_wise", "outstanding"):
            paid_by_work = {
                r["_id"]: int(r["received_amount"])
                for r in db.payments.aggregate(
                    [
                        {
                            "$match": {
                                "workId": {"$ne": None},
                                "paymentStatus": "received",
                                "paymentMethodLower": {"$ne": "udhar"},
                            }
                        },
                        {"$group": {"_id": "$workId", "received_amount": {"$sum": "$amount"}}},
                    ]
                )
            }
            if report_type == "work_wise":
                w_docs = list(db.work.find({"isArchived": False}).sort("createdAt", -1))
                rows = []
                for w in w_docs:
                    agreed = int(w.get("agreedAmount", 0))
                    rec = paid_by_work.get(w["id"], 0)
                    snap = w.get("personSnapshot") or {}
                    rows.append(
                        {
                            "id": w["id"],
                            "title": w["title"],
                            "person_name": snap.get("name"),
                            "category": w.get("category", "General"),
                            "status": w.get("status", "New"),
                            "deadline": w.get("deadline"),
                            "agreed_amount": agreed,
                            "received_amount": rec,
                            "pending_amount": max(0, agreed - rec),
                        }
                    )
                return {
                    "report_type": report_type,
                    "title": "Work-Wise Financial Report",
                    "start_date": start_d,
                    "end_date": end_d,
                    "count": len(rows),
                    "rows": rows,
                }

            w_docs = list(
                db.work.find({"isArchived": False, "status": {"$nin": ["Cancelled", "Cancelled / Rejected"]}})
            )
            rows = []
            for w in w_docs:
                agreed = int(w.get("agreedAmount", 0))
                rec = paid_by_work.get(w["id"], 0)
                pending = agreed - rec
                if pending > 0:
                    snap = w.get("personSnapshot") or {}
                    rows.append(
                        {
                            "id": w["id"],
                            "title": w["title"],
                            "person_name": snap.get("name"),
                            "person_phone": snap.get("phone"),
                            "agreed_amount": agreed,
                            "received_amount": rec,
                            "pending_amount": pending,
                        }
                    )
            rows.sort(key=lambda r: r["pending_amount"], reverse=True)

            direct_docs = list(
                db.payments.find({"paymentMethodLower": "udhar", "workId": None}).sort("paymentDate", -1)
            )
            people_phones = {
                p["id"]: p.get("phone")
                for p in db.people.find({"id": {"$in": [d["personId"] for d in direct_docs]}}, {"id": 1, "phone": 1})
            } if direct_docs else {}
            for d in direct_docs:
                amt = int(d["amount"])
                rows.append(
                    {
                        "id": d["id"],
                        "title": "Direct Citizen Udhar / Service",
                        "person_name": d.get("personName"),
                        "person_phone": people_phones.get(d["personId"]),
                        "agreed_amount": amt,
                        "received_amount": 0,
                        "pending_amount": amt,
                    }
                )
            return {
                "report_type": report_type,
                "title": "Outstanding / Udhar Report",
                "start_date": start_d,
                "end_date": end_d,
                "total_amount": sum(r["pending_amount"] for r in rows),
                "count": len(rows),
                "rows": rows,
            }

        if report_type == "dept_claims":
            docs = list(db.dept_work_orders.find({}).sort("id", -1))
            rows = []
            for d in docs:
                total_claim = int(d.get("totalClaimAmount", 0))
                amt_rec = int(d.get("amountReceived", 0))
                rows.append(
                    {
                        "dept_name": d["deptName"],
                        "scheme_name": d["schemeName"],
                        "order_ref": d.get("orderRef"),
                        "target_units": int(d.get("targetUnits", 0)),
                        "completed_units": int(d.get("completedUnits", 0)),
                        "unit_rate": int(d.get("unitRate", 2000)),
                        "total_claim_amount": total_claim,
                        "amount_received": amt_rec,
                        "claim_status": d["claimStatus"],
                        "submission_date": d.get("submissionDate"),
                        "disbursement_date": d.get("disbursementDate"),
                        "pending_amount": max(0, total_claim - amt_rec),
                    }
                )
            return {
                "report_type": report_type,
                "title": "State Dept ₹20/Unit Work Orders & Claims Report",
                "start_date": start_d,
                "end_date": end_d,
                "total_amount": sum(r["total_claim_amount"] for r in rows),
                "total_received": sum(r["amount_received"] for r in rows),
                "total_pending": sum(r["pending_amount"] for r in rows),
                "count": len(rows),
                "rows": rows,
            }

        if report_type == "panchayat_share":
            docs = list(db.work.find({"isArchived": False, "panchayatShare": {"$gt": 0}}).sort("createdAt", -1))
            rows = [
                {
                    "id": w["id"],
                    "title": w["title"],
                    "person_name": (w.get("personSnapshot") or {}).get("name"),
                    "service_category": w.get("serviceCategory", "General"),
                    "portal_name": w.get("portalName", ""),
                    "agreed_amount": int(w.get("agreedAmount", 0)),
                    "portal_cost": int(w.get("portalCost", 0)),
                    "panchayat_share": int(w.get("panchayatShare", 0)),
                    "vce_commission": int(w.get("vceCommission", 0)),
                    "status": w.get("status", "New"),
                    "created_at": format_utc_iso(w.get("createdAt")),
                }
                for w in docs
            ]
            return {
                "report_type": report_type,
                "title": "Gram Panchayat Revenue Share Report",
                "start_date": start_d,
                "end_date": end_d,
                "total_amount": sum(r["panchayat_share"] for r in rows),
                "count": len(rows),
                "rows": rows,
            }

        if report_type == "payment_method":
            rows = [
                {
                    "payment_method": r["_id"],
                    "transaction_count": int(r["transaction_count"]),
                    "total_amount": int(r["total_amount"]),
                }
                for r in db.payments.aggregate(
                    [
                        {"$match": {"paymentStatus": "received", **pay_date_flt}},
                        {
                            "$group": {
                                "_id": "$paymentMethod",
                                "transaction_count": {"$sum": 1},
                                "total_amount": {"$sum": "$amount"},
                            }
                        },
                        {"$sort": {"total_amount": -1}},
                    ]
                )
            ]
            return {
                "report_type": report_type,
                "title": "Payment Method Breakdown",
                "start_date": start_d,
                "end_date": end_d,
                "count": len(rows),
                "rows": rows,
            }

        if report_type == "balance_sheet":
            all_pays = list(db.payments.find({}))
            cash_in = sum(
                int(p["amount"]) for p in all_pays if p.get("paymentStatus") == "received" and p.get("paymentMethodLower") == "cash"
            )
            online_in = sum(
                int(p["amount"])
                for p in all_pays
                if p.get("paymentStatus") == "received" and p.get("paymentMethodLower") not in ("cash", "udhar")
            )
            direct_udhar_val = sum(
                int(p["amount"]) for p in all_pays if p.get("paymentMethodLower") == "udhar" and p.get("workId") is None
            )
            paid_by_work: Dict[int, int] = {}
            for p in all_pays:
                if p.get("workId") is not None and p.get("paymentStatus") == "received" and p.get("paymentMethodLower") != "udhar":
                    paid_by_work[p["workId"]] = paid_by_work.get(p["workId"], 0) + int(p["amount"])

            all_exps = list(db.expenses.find({"isArchived": False}))
            cash_out = sum(int(e["amount"]) for e in all_exps if e.get("paymentMethodLower") == "cash")
            online_out = sum(int(e["amount"]) for e in all_exps if e.get("paymentMethodLower") != "cash")

            topups = list(db.wallet_transactions.find({"transactionType": "topup"}))
            wallet_cash = sum(int(t["amount"]) for t in topups if self._is_wallet_cash_tx(t))
            wallet_online = sum(int(t["amount"]) for t in topups if not self._is_wallet_cash_tx(t))

            remits = list(db.panchayat_remittances.find({}))
            remit_cash = sum(int(r["amount"]) for r in remits if r.get("paymentMethodLower") == "cash")
            remit_online = sum(int(r["amount"]) for r in remits if r.get("paymentMethodLower") != "cash")
            panchayat_remitted = sum(int(r["amount"]) for r in remits)

            dept_orders = list(db.dept_work_orders.find({}))
            dept_in = sum(int(d.get("amountReceived", 0)) for d in dept_orders)
            accrued_dept = sum(
                int(d.get("totalClaimAmount", 0))
                - int(d.get("amountReceived", 0))
                - int(d.get("tdsDeducted", 0))
                - int(d.get("disallowedAmount", 0))
                for d in dept_orders
                if d.get("claimStatus") != "Disbursed"
            )
            tds_receivable = sum(int(d.get("tdsDeducted", 0)) for d in dept_orders)

            cash_in_hand = cash_in - (cash_out + wallet_cash + remit_cash)
            bank_balance = (online_in + dept_in) - (online_out + wallet_online + remit_online)
            wallet_float = sum(int(w.get("currentBalance", 0)) for w in db.portal_wallets.find({}))

            active_work = list(db.work.find({"isArchived": False}))
            udhar_work = sum(
                max(0, int(w.get("agreedAmount", 0)) - paid_by_work.get(w["id"], 0))
                for w in active_work
                if w.get("status") not in ("Cancelled", "Cancelled / Rejected")
            )
            accounts_receivable = udhar_work + direct_udhar_val
            panchayat_earned = sum(
                int(w.get("panchayatShare", 0))
                for w in active_work
                if w.get("status") in ("Completed", "Completed / Delivered")
            )

            total_assets = (
                cash_in_hand
                + bank_balance
                + wallet_float
                + accounts_receivable
                + max(0, accrued_dept)
                + tds_receivable
            )
            panchayat_payable = max(0, panchayat_earned - panchayat_remitted)
            total_liabilities = panchayat_payable
            equity = total_assets - total_liabilities

            rows = [
                {"category": "Current Assets", "item": "Cash in Hand (Center Drawer)", "amount": cash_in_hand},
                {"category": "Current Assets", "item": "Bank / UPI Settlement Balance", "amount": bank_balance},
                {
                    "category": "Current Assets",
                    "item": "Prepaid Portal Wallets Float (AnyRoR, Digital Gujarat, CSC)",
                    "amount": wallet_float,
                },
                {"category": "Current Assets", "item": "Citizen Accounts Receivable (Udhar Khata)", "amount": accounts_receivable},
                {"category": "Current Assets", "item": "Accrued State Dept Work Claims", "amount": max(0, accrued_dept)},
                {"category": "Current Assets", "item": "TDS Receivable Tax Asset (Sec 194C)", "amount": tds_receivable},
                {"category": "Current Liabilities", "item": "Gram Panchayat Revenue Share Payable", "amount": panchayat_payable},
                {"category": "Proprietor Equity", "item": "VCE Accumulated Surplus / Center Net Worth", "amount": equity},
            ]
            return {
                "report_type": report_type,
                "title": "Statement of Financial Position (Balance Sheet)",
                "start_date": start_d,
                "end_date": end_d,
                "total_assets": total_assets,
                "total_liabilities": total_liabilities,
                "equity": equity,
                "count": len(rows),
                "rows": rows,
            }

        if report_type == "accrual_pnl":
            vce_comm = 0
            for w in db.work.find({"isArchived": False, "status": {"$in": ["Completed", "Completed / Delivered"]}}):
                sd, cd = w.get("startDate"), w.get("completedDate")
                in_start = (not start_d) or (sd is not None and sd >= start_d) or (cd is not None and cd >= start_d)
                in_end = (not end_d) or (sd is not None and sd <= end_d) or (cd is not None and cd <= end_d)
                if in_start and in_end:
                    vce_comm += int(w.get("vceCommission", 0))

            dept_rev = sum(
                int(d.get("amountReceived", 0))
                for d in db.dept_work_orders.find(self._date_flt("disbursementDate", start_d, end_d))
            )
            direct_rev = sum(
                int(p["amount"])
                for p in db.payments.find(
                    {"workId": None, "paymentStatus": "received", "paymentMethodLower": {"$ne": "udhar"}, **pay_date_flt}
                )
            )
            total_operating_revenue = vce_comm + dept_rev + direct_rev
            total_exp = sum(int(e["amount"]) for e in db.expenses.find({"isArchived": False, **exp_date_flt}))
            net_operating_profit = total_operating_revenue - total_exp
            presumptive_income_44ada = int(total_operating_revenue * 0.5)
            rows = [
                {"component": "Operating Revenue", "detail": "e-Gram Service Commissions (AnyRoR, Digital Gujarat)", "amount": vce_comm},
                {"component": "Operating Revenue", "detail": "Direct Counter Walk-in Service Fees", "amount": direct_rev},
                {"component": "Operating Revenue", "detail": "State Dept ₹20/Unit Survey Work Claims Disbursed", "amount": dept_rev},
                {"component": "Operating Expense", "detail": "Center Consumables & Operational Expenses", "amount": total_exp},
                {"component": "Net Operating Surplus", "detail": "Net Operating Profit Before Tax", "amount": net_operating_profit},
                {"component": "Income Tax Guidance", "detail": "Presumptive Taxable Income (50% u/s 44ADA)", "amount": presumptive_income_44ada},
            ]
            return {
                "report_type": report_type,
                "title": "Accrual Profit & Loss Statement (P&L)",
                "start_date": start_d,
                "end_date": end_d,
                "total_revenue": total_operating_revenue,
                "total_expenses": total_exp,
                "net_profit": net_operating_profit,
                "presumptive_taxable_turnover": total_operating_revenue,
                "presumptive_income_44ada": presumptive_income_44ada,
                "count": len(rows),
                "rows": rows,
            }

        # Default: cash-flow profit report
        rev_agg = list(
            db.payments.aggregate(
                [
                    {"$match": {"paymentStatus": "received", "paymentMethodLower": {"$ne": "udhar"}, **pay_date_flt}},
                    {"$group": {"_id": None, "s": {"$sum": "$amount"}}},
                ]
            )
        )
        exp_agg = list(
            db.expenses.aggregate(
                [
                    {"$match": {"isArchived": False, **exp_date_flt}},
                    {"$group": {"_id": None, "s": {"$sum": "$amount"}}},
                ]
            )
        )
        rev = int((rev_agg[0] if rev_agg else {}).get("s", 0))
        exp = int((exp_agg[0] if exp_agg else {}).get("s", 0))
        return {
            "report_type": "profit",
            "title": "Cash-Flow Profit Report",
            "start_date": start_d,
            "end_date": end_d,
            "revenue": rev,
            "expenses": exp,
            "profit": rev - exp,
        }

    def get_financial_report(
        self,
        report_type: str,
        preset: str = "this_month",
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> Dict[str, Any]:
        start_d, end_d = get_date_range(preset, start_date, end_date)
        if self._use_mongo():
            return self._get_financial_report_mongo(report_type, start_d, end_d)

        with get_db(self.db_path) as conn:
            if report_type == "revenue":
                sql = """
                SELECT p.payment_date, p.payment_time, per.name AS person_name, 
                       w.title AS work_title, p.payment_method, p.amount, p.transaction_reference, p.notes
                FROM payments p
                JOIN people per ON p.person_id = per.id
                LEFT JOIN work w ON p.work_id = w.id
                WHERE p.payment_status = 'received' AND LOWER(p.payment_method) != 'udhar'
                """
                params = []
                if start_d:
                    sql += " AND p.payment_date >= ?"
                    params.append(start_d)
                if end_d:
                    sql += " AND p.payment_date <= ?"
                    params.append(end_d)
                sql += " ORDER BY p.payment_date DESC, p.payment_time DESC"
                rows = conn.execute(sql, params).fetchall()
                return {
                    "report_type": report_type,
                    "title": "Revenue Report",
                    "start_date": start_d,
                    "end_date": end_d,
                    "total_amount": sum(r["amount"] for r in rows),
                    "count": len(rows),
                    "rows": rows,
                }

            elif report_type == "expense":
                sql = """
                SELECT e.expense_date, e.expense_time, ec.name AS category_name, e.title,
                       e.vendor, e.amount, e.payment_method, w.title AS work_title, e.notes
                FROM expenses e
                LEFT JOIN expense_categories ec ON e.category_id = ec.id
                LEFT JOIN work w ON e.work_id = w.id
                WHERE e.is_archived = 0
                """
                params = []
                if start_d:
                    sql += " AND e.expense_date >= ?"
                    params.append(start_d)
                if end_d:
                    sql += " AND e.expense_date <= ?"
                    params.append(end_d)
                sql += " ORDER BY e.expense_date DESC, e.expense_time DESC"
                rows = conn.execute(sql, params).fetchall()
                return {
                    "report_type": report_type,
                    "title": "Expense Report",
                    "start_date": start_d,
                    "end_date": end_d,
                    "total_amount": sum(r["amount"] for r in rows),
                    "count": len(rows),
                    "rows": rows,
                }

            elif report_type == "person_wise":
                sql = """
                SELECT 
                    p.id, p.name, p.phone, p.company,
                    COALESCE(w_sub.work_count, 0) AS work_count,
                    COALESCE(w_sub.work_agreed, 0) AS work_agreed,
                    COALESCE(pay_sub.total_received, 0) AS total_received,
                    COALESCE(pay_sub.direct_udhar, 0) AS direct_udhar,
                    COALESCE(pay_sub.direct_received, 0) AS direct_received
                FROM people p
                LEFT JOIN (
                    SELECT 
                        person_id,
                        COUNT(id) AS work_count,
                        COALESCE(SUM(CASE WHEN status NOT IN ('Cancelled', 'Cancelled / Rejected') THEN agreed_amount ELSE 0 END), 0) AS work_agreed
                    FROM work
                    WHERE is_archived = 0
                    GROUP BY person_id
                ) w_sub ON w_sub.person_id = p.id
                LEFT JOIN (
                    SELECT 
                        person_id,
                        COALESCE(SUM(CASE WHEN payment_status = 'received' AND LOWER(payment_method) != 'udhar' THEN amount ELSE 0 END), 0) AS total_received,
                        COALESCE(SUM(CASE WHEN LOWER(payment_method) = 'udhar' AND work_id IS NULL THEN amount ELSE 0 END), 0) AS direct_udhar,
                        COALESCE(SUM(CASE WHEN payment_status = 'received' AND LOWER(payment_method) != 'udhar' AND work_id IS NULL THEN amount ELSE 0 END), 0) AS direct_received
                    FROM payments
                    GROUP BY person_id
                ) pay_sub ON pay_sub.person_id = p.id
                WHERE p.is_archived = 0
                ORDER BY (COALESCE(w_sub.work_agreed, 0) + COALESCE(pay_sub.direct_udhar, 0) + COALESCE(pay_sub.direct_received, 0)) DESC
                """
                raw_rows = conn.execute(sql).fetchall()
                rows = []
                for r in raw_rows:
                    rd = dict(r)
                    work_agreed = rd.pop("work_agreed", 0) or 0
                    direct_udhar = rd.pop("direct_udhar", 0) or 0
                    direct_received = rd.pop("direct_received", 0) or 0
                    total_received = rd.get("total_received", 0) or 0

                    total_agreed = work_agreed + direct_udhar + direct_received
                    work_received = total_received - direct_received
                    work_pending = max(0, work_agreed - work_received)
                    rd["total_agreed"] = total_agreed
                    rd["total_pending"] = work_pending + direct_udhar
                    rows.append(rd)
                return {
                    "report_type": report_type,
                    "title": "Person-Wise Financial Summary",
                    "start_date": start_d,
                    "end_date": end_d,
                    "count": len(rows),
                    "rows": rows,
                }

            elif report_type == "work_wise":
                sql = """
                SELECT 
                    w.id, w.title, p.name AS person_name, w.category, w.status, w.deadline,
                    w.agreed_amount,
                    COALESCE(SUM(CASE WHEN pay.payment_status = 'received' AND LOWER(pay.payment_method) != 'udhar' THEN pay.amount ELSE 0 END), 0) AS received_amount
                FROM work w
                JOIN people p ON w.person_id = p.id
                LEFT JOIN payments pay ON pay.work_id = w.id
                WHERE w.is_archived = 0
                GROUP BY w.id, p.id
                ORDER BY w.created_at DESC
                """
                rows = conn.execute(sql).fetchall()
                for r in rows:
                    r["pending_amount"] = max(0, r["agreed_amount"] - r["received_amount"])
                return {
                    "report_type": report_type,
                    "title": "Work-Wise Financial Report",
                    "start_date": start_d,
                    "end_date": end_d,
                    "count": len(rows),
                    "rows": rows,
                }

            elif report_type == "outstanding":
                sql = """
                SELECT 
                    w.id, w.title, p.name AS person_name, p.phone AS person_phone,
                    w.agreed_amount,
                    COALESCE(SUM(CASE WHEN pay.payment_status = 'received' AND LOWER(pay.payment_method) != 'udhar' THEN pay.amount ELSE 0 END), 0) AS received_amount
                FROM work w
                JOIN people p ON w.person_id = p.id
                LEFT JOIN payments pay ON pay.work_id = w.id
                WHERE w.is_archived = 0 AND w.status NOT IN ('Cancelled', 'Cancelled / Rejected')
                GROUP BY w.id, p.id
                HAVING (w.agreed_amount - COALESCE(SUM(CASE WHEN pay.payment_status = 'received' AND LOWER(pay.payment_method) != 'udhar' THEN pay.amount ELSE 0 END), 0)) > 0
                ORDER BY (w.agreed_amount - COALESCE(SUM(CASE WHEN pay.payment_status = 'received' AND LOWER(pay.payment_method) != 'udhar' THEN pay.amount ELSE 0 END), 0)) DESC
                """
                raw_rows = conn.execute(sql).fetchall()
                rows = []
                for r in raw_rows:
                    rd = dict(r)
                    rd["pending_amount"] = rd["agreed_amount"] - rd["received_amount"]
                    rows.append(rd)

                direct_udhar_sql = """
                SELECT 
                    p.id, 'Direct Citizen Udhar / Service' AS title, per.name AS person_name, per.phone AS person_phone,
                    p.amount AS agreed_amount, 0 AS received_amount, p.amount AS pending_amount
                FROM payments p
                JOIN people per ON p.person_id = per.id
                WHERE LOWER(p.payment_method) = 'udhar' AND p.work_id IS NULL
                ORDER BY p.payment_date DESC
                """
                for dr in conn.execute(direct_udhar_sql).fetchall():
                    rows.append(dict(dr))

                return {
                    "report_type": report_type,
                    "title": "Outstanding / Udhar Report",
                    "start_date": start_d,
                    "end_date": end_d,
                    "total_amount": sum(r["pending_amount"] for r in rows),
                    "count": len(rows),
                    "rows": rows,
                }

            elif report_type == "dept_claims":
                sql = """
                SELECT dept_name, scheme_name, order_ref, target_units, completed_units, unit_rate,
                       total_claim_amount, amount_received, claim_status, submission_date, disbursement_date
                FROM dept_work_orders
                ORDER BY id DESC
                """
                rows = conn.execute(sql).fetchall()
                for r in rows:
                    r["pending_amount"] = max(0, r["total_claim_amount"] - r["amount_received"])
                return {
                    "report_type": report_type,
                    "title": "State Dept ₹20/Unit Work Orders & Claims Report",
                    "start_date": start_d,
                    "end_date": end_d,
                    "total_amount": sum(r["total_claim_amount"] for r in rows),
                    "total_received": sum(r["amount_received"] for r in rows),
                    "total_pending": sum(r["pending_amount"] for r in rows),
                    "count": len(rows),
                    "rows": rows,
                }

            elif report_type == "panchayat_share":
                sql = """
                SELECT w.id, w.title, p.name AS person_name, w.service_category, w.portal_name,
                       w.agreed_amount, w.portal_cost, w.panchayat_share, w.vce_commission, w.status, w.created_at
                FROM work w
                JOIN people p ON w.person_id = p.id
                WHERE w.is_archived = 0 AND w.panchayat_share > 0
                ORDER BY w.created_at DESC
                """
                rows = conn.execute(sql).fetchall()
                return {
                    "report_type": report_type,
                    "title": "Gram Panchayat Revenue Share Report",
                    "start_date": start_d,
                    "end_date": end_d,
                    "total_amount": sum(r["panchayat_share"] for r in rows),
                    "count": len(rows),
                    "rows": rows,
                }

            elif report_type == "payment_method":
                sql = """
                SELECT payment_method, COUNT(id) AS transaction_count, SUM(amount) AS total_amount
                FROM payments
                WHERE payment_status = 'received'
                """
                params = []
                if start_d:
                    sql += " AND payment_date >= ?"
                    params.append(start_d)
                if end_d:
                    sql += " AND payment_date <= ?"
                    params.append(end_d)
                sql += " GROUP BY payment_method ORDER BY total_amount DESC"
                rows = conn.execute(sql, params).fetchall()
                return {
                    "report_type": report_type,
                    "title": "Payment Method Breakdown",
                    "start_date": start_d,
                    "end_date": end_d,
                    "count": len(rows),
                    "rows": rows,
                }

            elif report_type == "balance_sheet":
                cash_in = conn.execute("SELECT COALESCE(SUM(amount), 0) AS s FROM payments WHERE payment_status = 'received' AND LOWER(payment_method) = 'cash'").fetchone()["s"]
                cash_out = conn.execute("SELECT COALESCE(SUM(amount), 0) AS s FROM expenses WHERE is_archived = 0 AND LOWER(payment_method) = 'cash'").fetchone()["s"]
                wallet_cash = conn.execute("SELECT COALESCE(SUM(amount), 0) AS s FROM wallet_transactions WHERE transaction_type = 'topup' AND (LOWER(notes) LIKE '%[cash]%' OR LOWER(notes) LIKE '%cash%')").fetchone()["s"]
                remit_cash = conn.execute("SELECT COALESCE(SUM(amount), 0) AS s FROM panchayat_remittances WHERE LOWER(payment_method) = 'cash'").fetchone()["s"]
                cash_in_hand = cash_in - (cash_out + wallet_cash + remit_cash)

                online_in = conn.execute("SELECT COALESCE(SUM(amount), 0) AS s FROM payments WHERE payment_status = 'received' AND LOWER(payment_method) != 'cash' AND LOWER(payment_method) != 'udhar'").fetchone()["s"]
                dept_in = conn.execute("SELECT COALESCE(SUM(amount_received), 0) AS s FROM dept_work_orders").fetchone()["s"]
                online_out = conn.execute("SELECT COALESCE(SUM(amount), 0) AS s FROM expenses WHERE is_archived = 0 AND LOWER(payment_method) != 'cash'").fetchone()["s"]
                wallet_online = conn.execute("SELECT COALESCE(SUM(amount), 0) AS s FROM wallet_transactions WHERE transaction_type = 'topup' AND NOT (LOWER(notes) LIKE '%[cash]%' OR LOWER(notes) LIKE '%cash%')").fetchone()["s"]
                remit_online = conn.execute("SELECT COALESCE(SUM(amount), 0) AS s FROM panchayat_remittances WHERE LOWER(payment_method) != 'cash'").fetchone()["s"]
                bank_balance = (online_in + dept_in) - (online_out + wallet_online + remit_online)

                wallet_float = conn.execute("SELECT COALESCE(SUM(current_balance), 0) AS s FROM portal_wallets").fetchone()["s"]

                udhar_row = conn.execute("""
                    SELECT COALESCE(SUM(w.agreed_amount - COALESCE(p.paid, 0)), 0) AS s
                    FROM work w
                    LEFT JOIN (SELECT work_id, SUM(amount) AS paid FROM payments WHERE payment_status = 'received' AND LOWER(payment_method) != 'udhar' GROUP BY work_id) p ON p.work_id = w.id
                    WHERE w.is_archived = 0 AND w.status NOT IN ('Cancelled', 'Cancelled / Rejected') AND (w.agreed_amount - COALESCE(p.paid, 0)) > 0
                """).fetchone()["s"]
                direct_udhar_val = conn.execute(
                    "SELECT COALESCE(SUM(amount), 0) AS s FROM payments WHERE LOWER(payment_method) = 'udhar' AND work_id IS NULL"
                ).fetchone()["s"]
                accounts_receivable = udhar_row + direct_udhar_val

                accrued_dept = conn.execute("SELECT COALESCE(SUM(total_claim_amount - amount_received - COALESCE(tds_deducted, 0) - COALESCE(disallowed_amount, 0)), 0) AS s FROM dept_work_orders WHERE claim_status != 'Disbursed'").fetchone()["s"]
                tds_receivable = conn.execute("SELECT COALESCE(SUM(tds_deducted), 0) AS s FROM dept_work_orders").fetchone()["s"]

                total_assets = cash_in_hand + bank_balance + wallet_float + accounts_receivable + max(0, accrued_dept) + tds_receivable

                panchayat_earned = conn.execute("SELECT COALESCE(SUM(panchayat_share), 0) AS s FROM work WHERE is_archived = 0 AND status IN ('Completed', 'Completed / Delivered')").fetchone()["s"]
                panchayat_remitted = conn.execute("SELECT COALESCE(SUM(amount), 0) AS s FROM panchayat_remittances").fetchone()["s"]
                panchayat_payable = max(0, panchayat_earned - panchayat_remitted)
                total_liabilities = panchayat_payable
                equity = total_assets - total_liabilities

                rows = [
                    {"category": "Current Assets", "item": "Cash in Hand (Center Drawer)", "amount": cash_in_hand},
                    {"category": "Current Assets", "item": "Bank / UPI Settlement Balance", "amount": bank_balance},
                    {"category": "Current Assets", "item": "Prepaid Portal Wallets Float (AnyRoR, Digital Gujarat, CSC)", "amount": wallet_float},
                    {"category": "Current Assets", "item": "Citizen Accounts Receivable (Udhar Khata)", "amount": accounts_receivable},
                    {"category": "Current Assets", "item": "Accrued State Dept Work Claims", "amount": max(0, accrued_dept)},
                    {"category": "Current Assets", "item": "TDS Receivable Tax Asset (Sec 194C)", "amount": tds_receivable},
                    {"category": "Current Liabilities", "item": "Gram Panchayat Revenue Share Payable", "amount": panchayat_payable},
                    {"category": "Proprietor Equity", "item": "VCE Accumulated Surplus / Center Net Worth", "amount": equity},
                ]
                return {
                    "report_type": report_type,
                    "title": "Statement of Financial Position (Balance Sheet)",
                    "start_date": start_d,
                    "end_date": end_d,
                    "total_assets": total_assets,
                    "total_liabilities": total_liabilities,
                    "equity": equity,
                    "count": len(rows),
                    "rows": rows,
                }

            elif report_type == "accrual_pnl":
                comm_sql = "SELECT COALESCE(SUM(vce_commission), 0) AS s FROM work WHERE is_archived = 0 AND status IN ('Completed', 'Completed / Delivered')"
                comm_params = []
                if start_d:
                    comm_sql += " AND (start_date >= ? OR completed_date >= ?)"
                    comm_params.extend([start_d, start_d])
                if end_d:
                    comm_sql += " AND (start_date <= ? OR completed_date <= ?)"
                    comm_params.extend([end_d, end_d])
                vce_comm = conn.execute(comm_sql, comm_params).fetchone()["s"]

                dept_sql = "SELECT COALESCE(SUM(amount_received), 0) AS s FROM dept_work_orders WHERE 1=1"
                dept_params = []
                if start_d:
                    dept_sql += " AND disbursement_date >= ?"
                    dept_params.append(start_d)
                if end_d:
                    dept_sql += " AND disbursement_date <= ?"
                    dept_params.append(end_d)
                dept_rev = conn.execute(dept_sql, dept_params).fetchone()["s"]

                direct_sql = "SELECT COALESCE(SUM(amount), 0) AS s FROM payments WHERE work_id IS NULL AND payment_status = 'received' AND LOWER(payment_method) != 'udhar'"
                direct_params = []
                if start_d:
                    direct_sql += " AND payment_date >= ?"
                    direct_params.append(start_d)
                if end_d:
                    direct_sql += " AND payment_date <= ?"
                    direct_params.append(end_d)
                direct_rev = conn.execute(direct_sql, direct_params).fetchone()["s"]

                total_operating_revenue = vce_comm + dept_rev + direct_rev

                exp_sql = "SELECT COALESCE(SUM(amount), 0) AS s FROM expenses WHERE is_archived = 0"
                exp_params = []
                if start_d:
                    exp_sql += " AND expense_date >= ?"
                    exp_params.append(start_d)
                if end_d:
                    exp_sql += " AND expense_date <= ?"
                    exp_params.append(end_d)
                total_exp = conn.execute(exp_sql, exp_params).fetchone()["s"]

                net_operating_profit = total_operating_revenue - total_exp
                presumptive_income_44ada = int(total_operating_revenue * 0.5)

                rows = [
                    {"component": "Operating Revenue", "detail": "e-Gram Service Commissions (AnyRoR, Digital Gujarat)", "amount": vce_comm},
                    {"component": "Operating Revenue", "detail": "Direct Counter Walk-in Service Fees", "amount": direct_rev},
                    {"component": "Operating Revenue", "detail": "State Dept ₹20/Unit Survey Work Claims Disbursed", "amount": dept_rev},
                    {"component": "Operating Expense", "detail": "Center Consumables & Operational Expenses", "amount": total_exp},
                    {"component": "Net Operating Surplus", "detail": "Net Operating Profit Before Tax", "amount": net_operating_profit},
                    {"component": "Income Tax Guidance", "detail": "Presumptive Taxable Income (50% u/s 44ADA)", "amount": presumptive_income_44ada},
                ]
                return {
                    "report_type": report_type,
                    "title": "Accrual Profit & Loss Statement (P&L)",
                    "start_date": start_d,
                    "end_date": end_d,
                    "total_revenue": total_operating_revenue,
                    "total_expenses": total_exp,
                    "net_profit": net_operating_profit,
                    "presumptive_taxable_turnover": total_operating_revenue,
                    "presumptive_income_44ada": presumptive_income_44ada,
                    "count": len(rows),
                    "rows": rows,
                }

            else:
                rev_sql = "SELECT COALESCE(SUM(amount), 0) AS s FROM payments WHERE payment_status = 'received' AND LOWER(payment_method) != 'udhar'"
                exp_sql = "SELECT COALESCE(SUM(amount), 0) AS s FROM expenses WHERE is_archived = 0"
                params = []
                if start_d:
                    rev_sql += " AND payment_date >= ?"
                    exp_sql += " AND expense_date >= ?"
                    params.append(start_d)
                if end_d:
                    rev_sql += " AND payment_date <= ?"
                    exp_sql += " AND expense_date <= ?"
                    params.append(end_d)

                rev = conn.execute(rev_sql, params).fetchone()["s"]
                exp = conn.execute(exp_sql, params).fetchone()["s"]
                return {
                    "report_type": "profit",
                    "title": "Cash-Flow Profit Report",
                    "start_date": start_d,
                    "end_date": end_d,
                    "revenue": rev,
                    "expenses": exp,
                    "profit": rev - exp,
                }

    def export(
        self,
        report_type: str,
        format_type: str,
        preset: str = "this_month",
        start_date: str = None,
        end_date: str = None,
    ):
        """Generates exported content as string (CSV) or bytes (Excel/PDF)."""
        data = self.get_financial_report(report_type, preset, start_date, end_date)
        title = data.get("title", "Report")
        rows_data = data.get("rows", [])

        if report_type == "revenue":
            headers = ["Date", "Time", "Person", "Work", "Method", "Amount (₹)", "Reference", "Notes"]
            table_rows = [
                [
                    r["payment_date"],
                    r["payment_time"],
                    r["person_name"],
                    r.get("work_title") or "-",
                    r["payment_method"],
                    paise_to_rupees(r["amount"]),
                    r.get("transaction_reference") or "-",
                    r.get("notes") or "",
                ]
                for r in rows_data
            ]
        elif report_type == "expense":
            headers = ["Date", "Time", "Category", "Title", "Vendor", "Amount (₹)", "Method", "Notes"]
            table_rows = [
                [
                    r["expense_date"],
                    r["expense_time"],
                    r.get("category_name") or "General",
                    r["title"],
                    r.get("vendor") or "-",
                    paise_to_rupees(r["amount"]),
                    r["payment_method"],
                    r.get("notes") or "",
                ]
                for r in rows_data
            ]
        elif report_type == "person_wise":
            headers = ["Name", "Phone", "Company", "Work Items", "Agreed (₹)", "Received (₹)", "Pending (₹)"]
            table_rows = [
                [
                    r["name"],
                    r.get("phone") or "-",
                    r.get("company") or "-",
                    r["work_count"],
                    paise_to_rupees(r["total_agreed"]),
                    paise_to_rupees(r["total_received"]),
                    paise_to_rupees(r["total_pending"]),
                ]
                for r in rows_data
            ]
        elif report_type == "outstanding":
            headers = ["Work Title", "Person", "Phone", "Agreed (₹)", "Received (₹)", "Pending / Udhar (₹)"]
            table_rows = [
                [
                    r["title"],
                    r["person_name"],
                    r.get("person_phone") or "-",
                    paise_to_rupees(r["agreed_amount"]),
                    paise_to_rupees(r["received_amount"]),
                    paise_to_rupees(r["pending_amount"]),
                ]
                for r in rows_data
            ]
        elif report_type == "balance_sheet":
            headers = ["Classification", "Balance Sheet Item", "Amount (₹)"]
            table_rows = [[r["category"], r["item"], paise_to_rupees(r["amount"])] for r in rows_data]
        elif report_type == "accrual_pnl":
            headers = ["Component", "Details & Reference", "Amount (₹)"]
            table_rows = [[r["component"], r["detail"], paise_to_rupees(r["amount"])] for r in rows_data]
        elif report_type == "dept_claims":
            headers = [
                "Department",
                "Scheme / Task",
                "Order Ref",
                "Completed Units",
                "Rate (₹)",
                "Total Claim (₹)",
                "Received (₹)",
                "Pending (₹)",
                "Status",
            ]
            table_rows = [
                [
                    r["dept_name"],
                    r["scheme_name"],
                    r.get("order_ref") or "-",
                    str(r["completed_units"]),
                    paise_to_rupees(r["unit_rate"]),
                    paise_to_rupees(r["total_claim_amount"]),
                    paise_to_rupees(r["amount_received"]),
                    paise_to_rupees(r["pending_amount"]),
                    r["claim_status"],
                ]
                for r in rows_data
            ]
        elif report_type == "panchayat_share":
            headers = ["Application", "Citizen", "Service Category", "Total Fee (₹)", "Portal Cost (₹)", "GP Share (₹)", "VCE Share (₹)", "Status"]
            table_rows = [
                [
                    r["title"],
                    r["person_name"],
                    r.get("service_category") or "-",
                    paise_to_rupees(r["agreed_amount"]),
                    paise_to_rupees(r["portal_cost"]),
                    paise_to_rupees(r["panchayat_share"]),
                    paise_to_rupees(r["vce_commission"]),
                    r["status"],
                ]
                for r in rows_data
            ]
        else:
            headers = ["Work Title", "Person", "Category", "Status", "Deadline", "Agreed (₹)", "Received (₹)", "Pending (₹)"]
            table_rows = [
                [
                    r["title"],
                    r["person_name"],
                    r["category"],
                    r["status"],
                    r.get("deadline") or "-",
                    paise_to_rupees(r["agreed_amount"]),
                    paise_to_rupees(r["received_amount"]),
                    paise_to_rupees(r["pending_amount"]),
                ]
                for r in rows_data
            ]

        if format_type == "csv":
            return generate_csv(headers, table_rows), "text/csv"
        elif format_type == "excel":
            return generate_excel(title, headers, table_rows), "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        elif format_type == "pdf":
            summary = {
                "Period": f"{data.get('start_date') or 'All time'} to {data.get('end_date') or 'Present'}",
                "Count": str(len(table_rows)),
                "Total Amount": format_inr(data.get("total_amount", 0)) if "total_amount" in data else "-",
            }
            return generate_pdf(title, headers, table_rows, summary), "application/pdf"
        else:
            raise ValueError(f"Unsupported format: {format_type}")
