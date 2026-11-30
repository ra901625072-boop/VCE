"""Service for Dashboard analytics, cash-flow metrics, and charts."""
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from backend.database.connection import get_db, get_mongo_db, is_mongodb
from backend.database.models import format_utc_iso
from backend.schemas.dashboard import BreakdownItem, DashboardResponse, MetricSummary, TrendPoint
from backend.services.expense_service import ExpenseService
from backend.services.payment_service import PaymentService
from backend.utils.dates import current_date_str, get_date_range


class DashboardService:
    def __init__(self, db_path: str = None):
        self.db_path = db_path

    def _use_mongo(self) -> bool:
        return self.db_path is None and is_mongodb()

    @staticmethod
    def _date_range_filter(field: str, start_d: Optional[str], end_d: Optional[str]) -> Dict[str, Any]:
        rng: Dict[str, Any] = {}
        if start_d:
            rng["$gte"] = start_d
        if end_d:
            rng["$lte"] = end_d
        return {field: rng} if rng else {}

    @staticmethod
    def _work_doc_to_api(w: Dict[str, Any]) -> Dict[str, Any]:
        snap = w.get("personSnapshot") or {}
        return {
            "id": w["id"],
            "person_id": w["personId"],
            "title": w["title"],
            "description": w.get("description"),
            "category": w.get("category", "General"),
            "agreed_amount": int(w.get("agreedAmount", 0)),
            "status": w.get("status", "New"),
            "priority": w.get("priority", "Medium"),
            "start_date": w.get("startDate"),
            "deadline": w.get("deadline"),
            "completed_date": w.get("completedDate"),
            "notes": w.get("notes"),
            "service_category": w.get("serviceCategory", "General"),
            "service_name": w.get("serviceName", ""),
            "portal_name": w.get("portalName", ""),
            "token_no": w.get("tokenNo", ""),
            "ack_no": w.get("ackNo", ""),
            "portal_cost": int(w.get("portalCost", 0)),
            "panchayat_share": int(w.get("panchayatShare", 0)),
            "vce_commission": int(w.get("vceCommission", 0)),
            "is_archived": bool(w.get("isArchived", False)),
            "created_at": format_utc_iso(w.get("createdAt")),
            "updated_at": format_utc_iso(w.get("updatedAt")),
            "person_name": snap.get("name"),
        }

    def _get_dashboard_data_mongo(
        self, preset: str, resolved_start: Optional[str], resolved_end: Optional[str]
    ) -> DashboardResponse:
        db = get_mongo_db()
        today = current_date_str()
        today_d = date.today()
        start_7d = (today_d - timedelta(days=6)).strftime("%Y-%m-%d")
        end_7d = today_d.strftime("%Y-%m-%d")

        pay_date_flt = self._date_range_filter("paymentDate", resolved_start, resolved_end)
        exp_date_flt = self._date_range_filter("expenseDate", resolved_start, resolved_end)

        # 1. Batched Payments Aggregation ($facet)
        pay_facets = list(
            db.payments.aggregate(
                [
                    {
                        "$facet": {
                            "today": [
                                {"$match": {"paymentDate": today, "paymentStatus": "received"}},
                                {
                                    "$group": {
                                        "_id": None,
                                        "rev": {
                                            "$sum": {
                                                "$cond": [{"$ne": ["$paymentMethodLower", "udhar"]}, "$amount", 0]
                                            }
                                        },
                                        "cashRev": {
                                            "$sum": {
                                                "$cond": [{"$eq": ["$paymentMethodLower", "cash"]}, "$amount", 0]
                                            }
                                        },
                                        "upiRev": {
                                            "$sum": {
                                                "$cond": [
                                                    {"$not": [{"$in": ["$paymentMethodLower", ["cash", "udhar"]]}]},
                                                    "$amount",
                                                    0,
                                                ]
                                            }
                                        },
                                    }
                                },
                            ],
                            "period": [
                                {
                                    "$match": {
                                        "paymentStatus": "received",
                                        "paymentMethodLower": {"$ne": "udhar"},
                                        **pay_date_flt,
                                    }
                                },
                                {"$group": {"_id": None, "rev": {"$sum": "$amount"}}},
                            ],
                            "directUdhar": [
                                {"$match": {"paymentMethodLower": "udhar", "workId": None}},
                                {"$group": {"_id": None, "directPending": {"$sum": "$amount"}}},
                            ],
                            "trend7d": [
                                {
                                    "$match": {
                                        "paymentDate": {"$gte": start_7d, "$lte": end_7d},
                                        "paymentStatus": "received",
                                        "paymentMethodLower": {"$ne": "udhar"},
                                    }
                                },
                                {"$group": {"_id": "$paymentDate", "s": {"$sum": "$amount"}}},
                            ],
                            "byMethod": [
                                {"$match": pay_date_flt} if pay_date_flt else {"$match": {}},
                                {
                                    "$group": {
                                        "_id": "$paymentMethod",
                                        "amount": {"$sum": "$amount"},
                                        "count": {"$sum": 1},
                                    }
                                },
                                {"$sort": {"amount": -1}},
                            ],
                            "directComm": [
                                {
                                    "$match": {
                                        "workId": None,
                                        "paymentStatus": "received",
                                        "paymentMethodLower": {"$ne": "udhar"},
                                        **pay_date_flt,
                                    }
                                },
                                {"$group": {"_id": None, "total": {"$sum": "$amount"}}},
                            ],
                            "byWorkReceived": [
                                {
                                    "$match": {
                                        "workId": {"$ne": None},
                                        "paymentStatus": "received",
                                        "paymentMethodLower": {"$ne": "udhar"},
                                    }
                                },
                                {"$group": {"_id": "$workId", "totalPaid": {"$sum": "$amount"}}},
                            ],
                        }
                    }
                ]
            )
        )[0]

        today_pay = (pay_facets["today"] or [{}])[0]
        today_revenue = int(today_pay.get("rev", 0))
        today_citizen_cash = int(today_pay.get("cashRev", 0))
        today_citizen_upi = int(today_pay.get("upiRev", 0))
        period_revenue = int(((pay_facets["period"] or [{}])[0]).get("rev", 0))
        direct_pending_udhar = int(((pay_facets["directUdhar"] or [{}])[0]).get("directPending", 0))
        period_direct_commission = int(((pay_facets["directComm"] or [{}])[0]).get("total", 0))
        rev_map = {r["_id"]: int(r["s"]) for r in pay_facets["trend7d"]}
        paid_by_work = {r["_id"]: int(r["totalPaid"]) for r in pay_facets["byWorkReceived"]}

        # 2. Batched Expenses Aggregation ($facet)
        exp_facets = list(
            db.expenses.aggregate(
                [
                    {"$match": {"isArchived": False}},
                    {
                        "$facet": {
                            "today": [
                                {"$match": {"expenseDate": today}},
                                {"$group": {"_id": None, "exp": {"$sum": "$amount"}}},
                            ],
                            "period": [
                                {"$match": exp_date_flt} if exp_date_flt else {"$match": {}},
                                {"$group": {"_id": None, "exp": {"$sum": "$amount"}}},
                            ],
                            "trend7d": [
                                {"$match": {"expenseDate": {"$gte": start_7d, "$lte": end_7d}}},
                                {"$group": {"_id": "$expenseDate", "s": {"$sum": "$amount"}}},
                            ],
                            "byCategory": [
                                {"$match": exp_date_flt} if exp_date_flt else {"$match": {}},
                                {
                                    "$group": {
                                        "_id": {"$ifNull": ["$categoryName", "Uncategorized"]},
                                        "amount": {"$sum": "$amount"},
                                        "count": {"$sum": 1},
                                    }
                                },
                                {"$sort": {"amount": -1}},
                            ],
                        }
                    },
                ]
            )
        )[0]

        today_expenses = int(((exp_facets["today"] or [{}])[0]).get("exp", 0))
        today_profit = today_revenue - today_expenses
        period_expenses = int(((exp_facets["period"] or [{}])[0]).get("exp", 0))
        period_profit = period_revenue - period_expenses
        exp_map = {r["_id"]: int(r["s"]) for r in exp_facets["trend7d"]}

        trend_points = []
        for i in range(6, -1, -1):
            day_str = (today_d - timedelta(days=i)).strftime("%Y-%m-%d")
            day_rev = rev_map.get(day_str, 0)
            day_exp = exp_map.get(day_str, 0)
            trend_points.append(
                TrendPoint(date=day_str, revenue=day_rev, expenses=day_exp, profit=day_rev - day_exp)
            )

        exp_cats = exp_facets["byCategory"]
        total_cat_amt = sum(int(c["amount"]) for c in exp_cats) or 1
        expenses_by_cat = [
            BreakdownItem(
                label=c["_id"],
                amount=int(c["amount"]),
                count=int(c["count"]),
                percentage=round((int(c["amount"]) / total_cat_amt) * 100, 1),
            )
            for c in exp_cats
        ]

        pay_meths = pay_facets["byMethod"]
        total_meth_amt = sum(int(m["amount"]) for m in pay_meths) or 1
        payments_by_method = [
            BreakdownItem(
                label=m["_id"],
                amount=int(m["amount"]),
                count=int(m["count"]),
                percentage=round((int(m["amount"]) / total_meth_amt) * 100, 1),
            )
            for m in pay_meths
        ]

        # 3. Active Work & Status Metrics
        active_work_docs = list(db.work.find({"isArchived": False}))
        cancelled_statuses = {"Cancelled", "Cancelled / Rejected"}
        completed_statuses = {"Completed", "Completed / Delivered"}
        closed_statuses = cancelled_statuses | completed_statuses

        today_work_items: List[Dict[str, Any]] = []
        upcoming_items: List[Dict[str, Any]] = []
        status_counts: Dict[str, int] = {}
        active_work_count = 0
        completed_work_count = 0
        period_agreed = 0
        work_pending_udhar = 0
        total_panchayat_share_earned = 0
        period_commission = 0

        start_dt = (
            datetime.strptime(resolved_start, "%Y-%m-%d").replace(tzinfo=timezone.utc) if resolved_start else None
        )
        end_dt = (
            datetime.strptime(resolved_end, "%Y-%m-%d").replace(hour=23, minute=59, second=59, tzinfo=timezone.utc)
            if resolved_end
            else None
        )

        for w in active_work_docs:
            st = w.get("status", "New")
            status_counts[st] = status_counts.get(st, 0) + 1
            created_str = format_utc_iso(w.get("createdAt")) or ""
            created_dt = w.get("createdAt")
            start_d_val = w.get("startDate")
            comp_d_val = w.get("completedDate")
            deadline_val = w.get("deadline")

            if st in completed_statuses:
                completed_work_count += 1
                total_panchayat_share_earned += int(w.get("panchayatShare", 0))
            elif st not in cancelled_statuses:
                active_work_count += 1
                if deadline_val and deadline_val >= today:
                    upcoming_items.append(w)

            is_today_w = (
                deadline_val == today
                or start_d_val == today
                or (st not in closed_statuses and created_str.startswith(today))
            )
            if is_today_w:
                today_work_items.append(w)

            if st not in cancelled_statuses:
                agreed = int(w.get("agreedAmount", 0))
                paid_amt = paid_by_work.get(w["id"], 0)
                if agreed > paid_amt:
                    work_pending_udhar += agreed - paid_amt

                in_start = (
                    (not resolved_start)
                    or (start_d_val is not None and start_d_val >= resolved_start)
                    or (created_dt is not None and start_dt is not None and created_dt >= start_dt)
                )
                in_end = (
                    (not resolved_end)
                    or (start_d_val is not None and start_d_val <= resolved_end)
                    or (created_dt is not None and end_dt is not None and created_dt <= end_dt)
                )
                if in_start and in_end:
                    period_agreed += agreed

            if st in completed_statuses:
                c_start = (
                    (not resolved_start)
                    or (start_d_val is not None and start_d_val >= resolved_start)
                    or (comp_d_val is not None and comp_d_val >= resolved_start)
                    or (created_dt is not None and start_dt is not None and created_dt >= start_dt)
                )
                c_end = (
                    (not resolved_end)
                    or (start_d_val is not None and start_d_val <= resolved_end)
                    or (comp_d_val is not None and comp_d_val <= resolved_end)
                    or (created_dt is not None and end_dt is not None and created_dt <= end_dt)
                )
                if c_start and c_end:
                    period_commission += int(w.get("vceCommission", 0))

        expected_profit = period_agreed - period_expenses
        total_pending_udhar = work_pending_udhar + direct_pending_udhar

        total_statuses = sum(status_counts.values()) or 1
        work_status_dist = [
            BreakdownItem(
                label=label, amount=0, count=cnt, percentage=round((cnt / total_statuses) * 100, 1)
            )
            for label, cnt in status_counts.items()
        ]

        today_work_items.sort(key=lambda w: w.get("deadline") or "")
        upcoming_items.sort(key=lambda w: w.get("deadline") or "")
        todays_work = [self._work_doc_to_api(w) for w in today_work_items[:5]]
        upcoming_deadlines = [self._work_doc_to_api(w) for w in upcoming_items[:5]]

        recent_payments = [
            PaymentService._mongo_to_api(d)
            for d in db.payments.find({}).sort([("paymentDate", -1), ("paymentTime", -1)]).limit(5)
        ]
        recent_expenses = [
            ExpenseService._mongo_to_api(d)
            for d in db.expenses.find({"isArchived": False}).sort([("expenseDate", -1), ("expenseTime", -1)]).limit(5)
        ]

        # 4. VCE Pali KPIs
        dept_docs = list(db.dept_work_orders.find({}).sort("id", -1))
        pending_dept_claims = 0
        tds_receivable = 0
        period_dept_received = 0
        pending_dept_orders: List[Dict[str, Any]] = []
        for d in dept_docs:
            tds = int(d.get("tdsDeducted", 0))
            disallowed = int(d.get("disallowedAmount", 0))
            tds_receivable += tds
            disb_date = d.get("disbursementDate")
            if ((not resolved_start) or (disb_date and disb_date >= resolved_start)) and (
                (not resolved_end) or (disb_date and disb_date <= resolved_end)
            ):
                period_dept_received += int(d.get("amountReceived", 0))
            if d.get("claimStatus") != "Disbursed":
                pending_amt = max(
                    0, int(d.get("totalClaimAmount", 0)) - int(d.get("amountReceived", 0)) - tds - disallowed
                )
                pending_dept_claims += pending_amt
                if len(pending_dept_orders) < 5:
                    pending_dept_orders.append(
                        {
                            "id": d["id"],
                            "dept_name": d["deptName"],
                            "scheme_name": d["schemeName"],
                            "order_ref": d.get("orderRef"),
                            "target_units": int(d.get("targetUnits", 0)),
                            "completed_units": int(d.get("completedUnits", 0)),
                            "unit_rate": int(d.get("unitRate", 2000)),
                            "total_claim_amount": int(d.get("totalClaimAmount", 0)),
                            "amount_received": int(d.get("amountReceived", 0)),
                            "tds_deducted": tds,
                            "disallowed_amount": disallowed,
                            "claim_status": d["claimStatus"],
                            "order_date": d.get("orderDate"),
                            "submission_date": d.get("submissionDate"),
                            "disbursement_date": d.get("disbursementDate"),
                            "notes": d.get("notes"),
                            "pending_claim_amount": pending_amt,
                            "created_at": format_utc_iso(d.get("createdAt")),
                            "updated_at": format_utc_iso(d.get("updatedAt")),
                        }
                    )

        wallets_docs = list(db.portal_wallets.find({}).sort("id", 1))
        portal_wallets_balance = sum(int(w.get("currentBalance", 0)) for w in wallets_docs)
        portal_wallets = [
            {
                "id": w["id"],
                "portal_name": w["portalName"],
                "current_balance": int(w.get("currentBalance", 0)),
                "min_alert_balance": int(w.get("minAlertBalance", 10000)),
                "last_recharge_date": w.get("lastRechargeDate"),
                "updated_at": format_utc_iso(w.get("updatedAt")),
                "is_low_balance": int(w.get("currentBalance", 0)) <= int(w.get("minAlertBalance", 10000)),
            }
            for w in wallets_docs
        ]

        remit_agg = list(
            db.panchayat_remittances.aggregate([{"$group": {"_id": None, "total": {"$sum": "$amount"}}}])
        )
        total_panchayat_remitted = int((remit_agg[0] if remit_agg else {}).get("total", 0))
        panchayat_share_payable = max(0, total_panchayat_share_earned - total_panchayat_remitted)
        net_commission_revenue = period_commission + period_dept_received + period_direct_commission

        prof_doc = db.panchayat_profile.find_one({"_id": "default"})
        panchayat_profile = (
            {
                "id": prof_doc.get("id", 1),
                "district": prof_doc.get("district", ""),
                "taluka": prof_doc.get("taluka", ""),
                "gram_panchayat": prof_doc.get("gramPanchayat", ""),
                "center_id": prof_doc.get("centerId", ""),
                "vce_name": prof_doc.get("vceName", ""),
                "vce_phone": prof_doc.get("vcePhone", ""),
                "talati_name": prof_doc.get("talatiName", ""),
                "updated_at": format_utc_iso(prof_doc.get("updatedAt")),
            }
            if prof_doc
            else None
        )

        metrics = MetricSummary(
            today_revenue=today_revenue,
            today_expenses=today_expenses,
            today_profit=today_profit,
            today_work_count=len(today_work_items),
            period_revenue=period_revenue,
            period_expenses=period_expenses,
            period_profit=period_profit,
            expected_profit=expected_profit,
            total_pending_udhar=total_pending_udhar,
            active_work_count=active_work_count,
            completed_work_count=completed_work_count,
            today_citizen_cash=today_citizen_cash,
            today_citizen_upi=today_citizen_upi,
            pending_dept_claims=pending_dept_claims,
            portal_wallets_balance=portal_wallets_balance,
            panchayat_share_payable=panchayat_share_payable,
            total_panchayat_share_earned=total_panchayat_share_earned,
            total_panchayat_remitted=total_panchayat_remitted,
            gross_citizen_collections=period_revenue,
            net_commission_revenue=net_commission_revenue,
            tds_receivable=tds_receivable,
        )

        return DashboardResponse(
            date_preset=preset,
            start_date=resolved_start,
            end_date=resolved_end,
            metrics=metrics,
            revenue_vs_expenses_trend=trend_points,
            expenses_by_category=expenses_by_cat,
            payments_by_method=payments_by_method,
            work_status_distribution=work_status_dist,
            todays_work=todays_work,
            upcoming_deadlines=upcoming_deadlines,
            recent_payments=recent_payments,
            recent_expenses=recent_expenses,
            panchayat_profile=panchayat_profile,
            portal_wallets=portal_wallets,
            pending_dept_orders=pending_dept_orders,
        )

    def get_dashboard_data(
        self,
        preset: str = "this_month",
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
    ) -> DashboardResponse:
        resolved_start, resolved_end = get_date_range(preset, start_date, end_date)
        if self._use_mongo():
            return self._get_dashboard_data_mongo(preset, resolved_start, resolved_end)

        today = current_date_str()
        with get_db(self.db_path) as conn:
            today_pay_row = conn.execute(
                """
                SELECT 
                    COALESCE(SUM(CASE WHEN LOWER(payment_method) != 'udhar' THEN amount ELSE 0 END), 0) AS rev,
                    COALESCE(SUM(CASE WHEN LOWER(payment_method) = 'cash' THEN amount ELSE 0 END), 0) AS cash_rev,
                    COALESCE(SUM(CASE WHEN LOWER(payment_method) NOT IN ('cash', 'udhar') THEN amount ELSE 0 END), 0) AS upi_rev
                FROM payments
                WHERE payment_date = ? 
                  AND payment_status = 'received'
                """,
                (today,),
            ).fetchone()
            today_revenue = today_pay_row["rev"] if today_pay_row else 0
            today_citizen_cash = today_pay_row["cash_rev"] if today_pay_row else 0
            today_citizen_upi = today_pay_row["upi_rev"] if today_pay_row else 0

            today_exp_row = conn.execute(
                "SELECT COALESCE(SUM(amount), 0) AS exp FROM expenses WHERE expense_date = ? AND is_archived = 0",
                (today,),
            ).fetchone()
            today_expenses = today_exp_row["exp"] if today_exp_row else 0
            today_profit = today_revenue - today_expenses

            today_work_count_row = conn.execute(
                """
                SELECT COUNT(*) AS c 
                FROM work 
                WHERE is_archived = 0 
                  AND (deadline = ? OR start_date = ? OR (status NOT IN ('Completed', 'Completed / Delivered', 'Cancelled', 'Cancelled / Rejected') AND created_at LIKE ?))
                """,
                (today, today, f"{today}%"),
            ).fetchone()
            today_work_count = today_work_count_row["c"] if today_work_count_row else 0

            period_pay_sql = """
            SELECT COALESCE(SUM(amount), 0) AS rev
            FROM payments
            WHERE payment_status = 'received' AND LOWER(payment_method) != 'udhar'
            """
            pay_params = []
            if resolved_start:
                period_pay_sql += " AND payment_date >= ?"
                pay_params.append(resolved_start)
            if resolved_end:
                period_pay_sql += " AND payment_date <= ?"
                pay_params.append(resolved_end)
            period_revenue = conn.execute(period_pay_sql, pay_params).fetchone()["rev"]

            period_exp_sql = "SELECT COALESCE(SUM(amount), 0) AS exp FROM expenses WHERE is_archived = 0"
            exp_params = []
            if resolved_start:
                period_exp_sql += " AND expense_date >= ?"
                exp_params.append(resolved_start)
            if resolved_end:
                period_exp_sql += " AND expense_date <= ?"
                exp_params.append(resolved_end)
            period_expenses = conn.execute(period_exp_sql, exp_params).fetchone()["exp"]

            period_profit = period_revenue - period_expenses

            period_work_sql = "SELECT COALESCE(SUM(agreed_amount), 0) AS agreed FROM work WHERE is_archived = 0 AND status NOT IN ('Cancelled', 'Cancelled / Rejected')"
            work_params = []
            if resolved_start:
                period_work_sql += " AND (start_date >= ? OR created_at >= ?)"
                work_params.extend([resolved_start, resolved_start])
            if resolved_end:
                period_work_sql += " AND (start_date <= ? OR created_at <= ?)"
                work_params.extend([resolved_end, f"{resolved_end} 23:59:59"])
            period_agreed = conn.execute(period_work_sql, work_params).fetchone()["agreed"]
            expected_profit = period_agreed - period_expenses

            outstanding_sql = """
            SELECT 
                COALESCE(SUM(
                    CASE WHEN (w.agreed_amount - COALESCE(paid.total_paid, 0)) > 0 
                         THEN (w.agreed_amount - COALESCE(paid.total_paid, 0)) 
                         ELSE 0 
                    END
                ), 0) AS total_pending
            FROM work w
            LEFT JOIN (
                SELECT work_id, SUM(amount) AS total_paid
                FROM payments
                WHERE payment_status = 'received' AND LOWER(payment_method) != 'udhar'
                GROUP BY work_id
            ) paid ON paid.work_id = w.id
            WHERE w.is_archived = 0 AND w.status NOT IN ('Cancelled', 'Cancelled / Rejected');
            """
            work_pending_udhar = conn.execute(outstanding_sql).fetchone()["total_pending"]
            direct_udhar_row = conn.execute(
                "SELECT COALESCE(SUM(amount), 0) AS direct_pending FROM payments WHERE LOWER(payment_method) = 'udhar' AND work_id IS NULL"
            ).fetchone()
            direct_pending_udhar = direct_udhar_row["direct_pending"] if direct_udhar_row else 0
            total_pending_udhar = work_pending_udhar + direct_pending_udhar

            work_counts = conn.execute(
                """
                SELECT 
                    SUM(CASE WHEN status NOT IN ('Completed', 'Completed / Delivered', 'Cancelled', 'Cancelled / Rejected') THEN 1 ELSE 0 END) AS active_c,
                    SUM(CASE WHEN status IN ('Completed', 'Completed / Delivered') THEN 1 ELSE 0 END) AS completed_c
                FROM work
                WHERE is_archived = 0
                """
            ).fetchone()
            active_work_count = work_counts["active_c"] or 0
            completed_work_count = work_counts["completed_c"] or 0

            today_d = date.today()
            start_7d = (today_d - timedelta(days=6)).strftime("%Y-%m-%d")
            end_7d = today_d.strftime("%Y-%m-%d")

            rev_rows = conn.execute(
                """
                SELECT payment_date, COALESCE(SUM(amount), 0) AS s 
                FROM payments 
                WHERE payment_date >= ? AND payment_date <= ? 
                  AND payment_status = 'received' 
                  AND LOWER(payment_method) != 'udhar'
                GROUP BY payment_date
                """,
                (start_7d, end_7d),
            ).fetchall()
            rev_map = {r["payment_date"]: r["s"] for r in rev_rows}

            exp_rows = conn.execute(
                """
                SELECT expense_date, COALESCE(SUM(amount), 0) AS s 
                FROM expenses 
                WHERE expense_date >= ? AND expense_date <= ? 
                  AND is_archived = 0
                GROUP BY expense_date
                """,
                (start_7d, end_7d),
            ).fetchall()
            exp_map = {r["expense_date"]: r["s"] for r in exp_rows}

            trend_points = []
            for i in range(6, -1, -1):
                day_str = (today_d - timedelta(days=i)).strftime("%Y-%m-%d")
                day_rev = rev_map.get(day_str, 0)
                day_exp = exp_map.get(day_str, 0)
                trend_points.append(
                    TrendPoint(date=day_str, revenue=day_rev, expenses=day_exp, profit=day_rev - day_exp)
                )

            exp_cat_sql = """
            SELECT COALESCE(ec.name, 'Uncategorized') AS label, SUM(e.amount) AS amount, COUNT(e.id) AS count
            FROM expenses e
            LEFT JOIN expense_categories ec ON e.category_id = ec.id
            WHERE e.is_archived = 0
            """
            cat_params = []
            if resolved_start:
                exp_cat_sql += " AND e.expense_date >= ?"
                cat_params.append(resolved_start)
            if resolved_end:
                exp_cat_sql += " AND e.expense_date <= ?"
                cat_params.append(resolved_end)
            exp_cat_sql += " GROUP BY ec.id, ec.name ORDER BY amount DESC"
            exp_cats = conn.execute(exp_cat_sql, cat_params).fetchall()

            total_cat_amt = sum(c["amount"] for c in exp_cats) or 1
            expenses_by_cat = [
                BreakdownItem(
                    label=c["label"],
                    amount=c["amount"],
                    count=c["count"],
                    percentage=round((c["amount"] / total_cat_amt) * 100, 1),
                )
                for c in exp_cats
            ]

            pay_meth_sql = """
            SELECT payment_method AS label, SUM(amount) AS amount, COUNT(id) AS count
            FROM payments
            WHERE 1=1
            """
            meth_params = []
            if resolved_start:
                pay_meth_sql += " AND payment_date >= ?"
                meth_params.append(resolved_start)
            if resolved_end:
                pay_meth_sql += " AND payment_date <= ?"
                meth_params.append(resolved_end)
            pay_meth_sql += " GROUP BY payment_method ORDER BY amount DESC"
            pay_meths = conn.execute(pay_meth_sql, meth_params).fetchall()

            total_meth_amt = sum(m["amount"] for m in pay_meths) or 1
            payments_by_method = [
                BreakdownItem(
                    label=m["label"],
                    amount=m["amount"],
                    count=m["count"],
                    percentage=round((m["amount"] / total_meth_amt) * 100, 1),
                )
                for m in pay_meths
            ]

            status_rows = conn.execute(
                """
                SELECT status AS label, COUNT(id) AS count
                FROM work
                WHERE is_archived = 0
                GROUP BY status
                """
            ).fetchall()
            total_statuses = sum(s["count"] for s in status_rows) or 1
            work_status_dist = [
                BreakdownItem(
                    label=s["label"],
                    amount=0,
                    count=s["count"],
                    percentage=round((s["count"] / total_statuses) * 100, 1),
                )
                for s in status_rows
            ]

            todays_work = conn.execute(
                """
                SELECT w.*, p.name AS person_name
                FROM work w
                JOIN people p ON w.person_id = p.id
                WHERE w.is_archived = 0 
                  AND (w.deadline = ? OR w.start_date = ? OR (w.status NOT IN ('Completed', 'Completed / Delivered', 'Cancelled', 'Cancelled / Rejected') AND w.created_at LIKE ?))
                ORDER BY w.deadline ASC
                LIMIT 5
                """,
                (today, today, f"{today}%"),
            ).fetchall()

            upcoming_deadlines = conn.execute(
                """
                SELECT w.*, p.name AS person_name
                FROM work w
                JOIN people p ON w.person_id = p.id
                WHERE w.is_archived = 0 
                  AND w.status NOT IN ('Completed', 'Completed / Delivered', 'Cancelled', 'Cancelled / Rejected')
                  AND w.deadline >= ?
                ORDER BY w.deadline ASC
                LIMIT 5
                """,
                (today,),
            ).fetchall()

            recent_payments = conn.execute(
                """
                SELECT p.*, per.name AS person_name, w.title AS work_title
                FROM payments p
                JOIN people per ON p.person_id = per.id
                LEFT JOIN work w ON p.work_id = w.id
                ORDER BY p.payment_date DESC, p.payment_time DESC
                LIMIT 5
                """
            ).fetchall()

            recent_expenses = conn.execute(
                """
                SELECT e.*, ec.name AS category_name, w.title AS work_title
                FROM expenses e
                LEFT JOIN expense_categories ec ON e.category_id = ec.id
                LEFT JOIN work w ON e.work_id = w.id
                WHERE e.is_archived = 0
                ORDER BY e.expense_date DESC, e.expense_time DESC
                LIMIT 5
                """
            ).fetchall()

            dept_claims_row = conn.execute(
                """SELECT COALESCE(SUM(total_claim_amount - amount_received - COALESCE(tds_deducted, 0) - COALESCE(disallowed_amount, 0)), 0) AS pending 
                   FROM dept_work_orders WHERE claim_status != 'Disbursed'"""
            ).fetchone()
            pending_dept_claims = max(0, dept_claims_row["pending"] if dept_claims_row else 0)

            tds_row = conn.execute("SELECT COALESCE(SUM(tds_deducted), 0) AS total FROM dept_work_orders").fetchone()
            tds_receivable = tds_row["total"] if tds_row else 0

            wallet_sum_row = conn.execute("SELECT COALESCE(SUM(current_balance), 0) AS total FROM portal_wallets").fetchone()
            portal_wallets_balance = wallet_sum_row["total"] if wallet_sum_row else 0

            earned_row = conn.execute(
                "SELECT COALESCE(SUM(panchayat_share), 0) AS total FROM work WHERE is_archived = 0 AND status IN ('Completed', 'Completed / Delivered')"
            ).fetchone()
            total_panchayat_share_earned = earned_row["total"] if earned_row else 0

            remitted_row = conn.execute("SELECT COALESCE(SUM(amount), 0) AS total FROM panchayat_remittances").fetchone()
            total_panchayat_remitted = remitted_row["total"] if remitted_row else 0
            panchayat_share_payable = max(0, total_panchayat_share_earned - total_panchayat_remitted)

            comm_sql = "SELECT COALESCE(SUM(vce_commission), 0) AS total FROM work WHERE is_archived = 0 AND status IN ('Completed', 'Completed / Delivered')"
            comm_params = []
            if resolved_start:
                comm_sql += " AND (start_date >= ? OR completed_date >= ? OR created_at >= ?)"
                comm_params.extend([resolved_start, resolved_start, resolved_start])
            if resolved_end:
                comm_sql += " AND (start_date <= ? OR completed_date <= ? OR created_at <= ?)"
                comm_params.extend([resolved_end, resolved_end, f"{resolved_end} 23:59:59"])
            period_commission = conn.execute(comm_sql, comm_params).fetchone()["total"]

            dept_disb_sql = "SELECT COALESCE(SUM(amount_received), 0) AS total FROM dept_work_orders WHERE 1=1"
            dept_params = []
            if resolved_start:
                dept_disb_sql += " AND disbursement_date >= ?"
                dept_params.append(resolved_start)
            if resolved_end:
                dept_disb_sql += " AND disbursement_date <= ?"
                dept_params.append(resolved_end)
            period_dept_received = conn.execute(dept_disb_sql, dept_params).fetchone()["total"]

            direct_comm_sql = "SELECT COALESCE(SUM(amount), 0) AS total FROM payments WHERE work_id IS NULL AND payment_status = 'received' AND LOWER(payment_method) != 'udhar'"
            direct_comm_params = []
            if resolved_start:
                direct_comm_sql += " AND payment_date >= ?"
                direct_comm_params.append(resolved_start)
            if resolved_end:
                direct_comm_sql += " AND payment_date <= ?"
                direct_comm_params.append(resolved_end)
            period_direct_commission = conn.execute(direct_comm_sql, direct_comm_params).fetchone()["total"]

            net_commission_revenue = period_commission + period_dept_received + period_direct_commission

            prof_row = conn.execute("SELECT * FROM panchayat_profile WHERE id = 1").fetchone()
            panchayat_profile = dict(prof_row) if prof_row else None

            wallets_rows = conn.execute("SELECT * FROM portal_wallets ORDER BY id ASC").fetchall()
            portal_wallets = []
            for w in wallets_rows:
                wd = dict(w)
                wd["is_low_balance"] = wd["current_balance"] <= wd["min_alert_balance"]
                portal_wallets.append(wd)

            dept_rows = conn.execute("SELECT * FROM dept_work_orders WHERE claim_status != 'Disbursed' ORDER BY id DESC LIMIT 5").fetchall()
            pending_dept_orders = []
            for d in dept_rows:
                dd = dict(d)
                dd["pending_claim_amount"] = max(
                    0,
                    dd["total_claim_amount"]
                    - dd["amount_received"]
                    - dd.get("tds_deducted", 0)
                    - dd.get("disallowed_amount", 0),
                )
                pending_dept_orders.append(dd)

            metrics = MetricSummary(
                today_revenue=today_revenue,
                today_expenses=today_expenses,
                today_profit=today_profit,
                today_work_count=today_work_count,
                period_revenue=period_revenue,
                period_expenses=period_expenses,
                period_profit=period_profit,
                expected_profit=expected_profit,
                total_pending_udhar=total_pending_udhar,
                active_work_count=active_work_count,
                completed_work_count=completed_work_count,
                today_citizen_cash=today_citizen_cash,
                today_citizen_upi=today_citizen_upi,
                pending_dept_claims=pending_dept_claims,
                portal_wallets_balance=portal_wallets_balance,
                panchayat_share_payable=panchayat_share_payable,
                total_panchayat_share_earned=total_panchayat_share_earned,
                total_panchayat_remitted=total_panchayat_remitted,
                gross_citizen_collections=period_revenue,
                net_commission_revenue=net_commission_revenue,
                tds_receivable=tds_receivable,
            )

            return DashboardResponse(
                date_preset=preset,
                start_date=resolved_start,
                end_date=resolved_end,
                metrics=metrics,
                revenue_vs_expenses_trend=trend_points,
                expenses_by_category=expenses_by_cat,
                payments_by_method=payments_by_method,
                work_status_distribution=work_status_dist,
                todays_work=todays_work,
                upcoming_deadlines=upcoming_deadlines,
                recent_payments=recent_payments,
                recent_expenses=recent_expenses,
                panchayat_profile=panchayat_profile,
                portal_wallets=portal_wallets,
                pending_dept_orders=pending_dept_orders,
            )
