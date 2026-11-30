/**
 * Domain Type Definitions — VCE Pali e-Gram Digital Center & Financial Ledger
 */

export interface User {
  id?: number;
  username: string;
  full_name?: string;
  role?: string;
  operator_id?: string;
}

export interface AuthSession {
  access_token: string;
  token_type: string;
  expires_at?: string;
  expires_in?: number;
  user: User;
}

export interface Citizen {
  id: number;
  name: string;
  phone: string;
  email?: string;
  village?: string;
  faliyu?: string;
  khata_no?: string;
  ration_card_no?: string;
  citizen_type?: string;
  notes?: string;
  tags?: string;
  total_work_count?: number;
  work_count?: number;
  active_work_count?: number;
  total_paid?: number;
  total_received?: number;
  total_agreed?: number;
  total_pending?: number;
  created_at?: string;
  updated_at?: string;
}

export interface ServiceItem {
  id: string;
  title: string;
  gujarati_title?: string;
  category: string;
  portal: string;
  portal_code?: string;
  citizen_fee: number; // in paise
  portal_deduction: number; // in paise
  panchayat_share: number; // in paise
  vce_commission: number; // in paise
  required_documents?: string[];
  notes?: string;
}

export interface WorkItem {
  id: number;
  person_id: number;
  person_name?: string;
  person_phone?: string;
  person_village?: string;
  title: string;
  description?: string;
  category: string;
  service_category?: string;
  agreed_amount: number; // paise
  received_amount: number; // paise
  pending_amount: number; // paise
  status: 'Received' | 'Processing' | 'Completed' | 'Delivered' | 'Rejected' | string;
  priority?: string;
  token_number?: string;
  token_no?: string;
  ack_no?: string;
  portal_name?: string;
  portal_app_id?: string;
  portal_cost?: number; // paise
  panchayat_share?: number; // paise
  vce_commission?: number; // paise
  payment_mode?: 'Cash' | 'UPI' | 'Bank Transfer' | 'Udhar' | string;
  is_mandated_govt_task?: boolean;
  start_date?: string;
  deadline?: string;
  completed_date?: string;
  notes?: string;
  created_at?: string;
  updated_at?: string;
}

export interface PaymentItem {
  id: number;
  work_id?: number;
  person_id?: number;
  person_name?: string;
  auto_create_person?: boolean;
  work_title?: string;
  amount: number; // paise
  payment_date: string;
  payment_time?: string;
  payment_method: 'Cash' | 'UPI' | 'Bank Transfer' | 'Udhar' | string;
  transaction_reference?: string;
  notes?: string;
  created_at?: string;
}

export interface ExpenseItem {
  id: number;
  title: string;
  amount: number; // paise
  expense_date: string;
  expense_time?: string;
  category_id?: number;
  category?: string;
  category_name?: string;
  vendor?: string;
  payment_method: 'Cash' | 'UPI' | 'Bank Transfer' | string;
  receipt_ref?: string;
  notes?: string;
  created_at?: string;
}

export interface PortalWallet {
  id: number;
  portal_name: string;
  balance?: number; // paise
  current_balance?: number; // paise
  low_balance_threshold?: number; // paise
  min_alert_balance?: number; // paise
  is_low_balance?: boolean;
  account_identifier?: string;
  last_topup_date?: string;
  last_topup_amount?: number;
  updated_at?: string;
}

export interface WalletTransaction {
  id: number;
  wallet_id: number;
  portal_name?: string;
  transaction_type: 'topup' | 'debit' | 'refund';
  amount: number; // paise
  reference?: string;
  notes?: string;
  created_at: string;
}

export interface PanchayatProfile {
  gram_panchayat: string;
  taluka: string;
  district: string;
  center_id: string;
  vce_name: string;
  vce_phone: string;
  talati_name?: string;
  sarpanch_name?: string;
  updated_at?: string;
}

export interface RojmelInflow {
  id: string | number;
  source?: string;
  title?: string;
  particulars?: string;
  token_number?: string;
  citizen_name?: string;
  person_name?: string;
  payment_mode?: 'Cash' | 'UPI' | string;
  payment_method?: 'Cash' | 'UPI' | string;
  amount: number; // paise
  created_at?: string;
}

export interface RojmelOutflow {
  id: string | number;
  category?: string;
  title?: string;
  particulars?: string;
  payment_mode?: 'Cash' | 'UPI' | string;
  payment_method?: 'Cash' | 'UPI' | string;
  amount: number; // paise
  created_at?: string;
}

export interface RojmelData {
  target_date?: string;
  date?: string;
  panchayat_profile?: PanchayatProfile;
  opening_drawer_cash?: number; // paise
  opening_bank_balance?: number; // paise
  opening_cash?: number; // paise
  opening_bank?: number; // paise
  total_aavak: number; // paise
  total_javak: number; // paise
  aavak_cash?: number; // paise
  aavak_upi?: number; // paise
  today_citizen_cash?: number; // paise
  today_citizen_upi?: number; // paise
  javak_cash?: number; // paise
  javak_upi?: number; // paise
  today_expenses_cash?: number; // paise
  today_expenses_online?: number; // paise
  closing_drawer_cash?: number; // paise
  closing_bank_balance?: number; // paise
  closing_cash?: number; // paise
  closing_bank?: number; // paise
  gross_cash_surplus?: number; // paise
  today_net_earnings?: number; // paise
  inflows?: RojmelInflow[];
  outflows?: RojmelOutflow[];
  aavak_entries?: RojmelInflow[];
  javak_entries?: RojmelOutflow[];
  entries?: any[];
  is_day_closed?: boolean;
  day_close_info?: any;
  closed_at?: string;
  closed_by?: string;
}

export interface DashboardMetrics {
  today_revenue: number; // paise
  today_expenses: number; // paise
  today_profit: number; // paise
  today_citizen_cash: number; // paise
  today_citizen_upi: number; // paise
  total_pending_udhar: number; // paise
  active_applications_count: number;
  period_revenue: number; // paise
  period_expenses: number; // paise
  period_profit: number; // paise
  net_commission_revenue?: number; // paise
  panchayat_share_payable?: number; // paise
  total_panchayat_remitted?: number; // paise
  portal_wallets_balance?: number; // paise
  pending_dept_claims?: number; // paise
}

export interface DashboardData {
  panchayat_profile: PanchayatProfile;
  metrics: DashboardMetrics;
  portal_wallets: PortalWallet[];
  pending_dept_orders: any[];
  todays_work: WorkItem[];
  revenue_vs_expenses_trend: any;
  expenses_by_category: {
    category?: string;
    label?: string;
    amount: number;
    percentage: number;
  }[];
}

export interface ReportRow {
  [key: string]: any;
}

export interface ReportData {
  title: string;
  report_type: string;
  period: string;
  total_amount?: number;
  totals?: any;
  revenue?: number;
  expenses?: number;
  profit?: number;
  columns?: string[];
  rows: ReportRow[];
}

// ---------------------------------------------------------------------------
// VCE Smart Copilot (Multimodal AI Transaction & Query Assistant)
// ---------------------------------------------------------------------------

export interface AIWarning {
  code: string;
  severity: 'error' | 'warning' | 'info';
  message: string;
  field?: string | null;
  existing_id?: number | null;
}

export interface AICitizenCandidate {
  id: number;
  name: string;
  phone?: string | null;
  village?: string;
  khata_no?: string;
  ration_card_no?: string;
  total_pending: number; // paise
  score: number;
}

export interface AICitizenMatch {
  match_type: 'existing' | 'new' | 'walk_in';
  person_id?: number | null;
  existing_citizen?: AICitizenCandidate | null;
  proposed_citizen?: {
    name: string;
    phone?: string | null;
    village?: string;
    aadhaar_last4?: string;
    khata_no?: string;
    ration_card_no?: string;
    citizen_type?: string;
    notes?: string;
  } | null;
  candidates: AICitizenCandidate[];
}

export interface AIServiceMatch {
  service_id?: string | null;
  name: string;
  name_gu?: string;
  category: string;
  portal: string;
  standard_fee: number; // paise
  portal_cost: number; // paise
  panchayat_share: number; // paise
  vce_commission: number; // paise
}

export interface AIPaymentSplit {
  total_amount: number; // paise
  received_amount: number; // paise
  udhar_amount: number; // paise
  payment_method: string;
  transaction_reference?: string | null;
  payment_date?: string | null;
  payment_time?: string | null;
  notes?: string | null;
}

export interface AIWorkDraft {
  title: string;
  description?: string | null;
  category: string;
  service_category: string;
  service_name: string;
  portal_name: string;
  agreed_amount: number; // paise
  portal_cost: number; // paise
  panchayat_share: number; // paise
  vce_commission: number; // paise
  status: string;
  priority: string;
  start_date?: string | null;
  ack_no?: string;
  token_no?: string;
  notes?: string | null;
}

export interface AIExpenseDraft {
  title: string;
  category_id?: number | null;
  category_name?: string | null;
  amount: number; // paise
  payment_method: string;
  expense_date: string;
  expense_time: string;
  vendor?: string | null;
  receipt_ref?: string | null;
  work_id?: number | null;
  notes?: string | null;
}

export interface AIWalletTopupDraft {
  wallet_id?: number | null;
  portal_name: string;
  amount: number; // paise
  payment_method: string;
  reference_no?: string | null;
  transaction_date?: string | null;
  notes?: string | null;
}

export interface AIDeptOrderDraft {
  order_id?: number | null;
  dept_name: string;
  scheme_name: string;
  order_ref?: string | null;
  target_units: number;
  completed_units: number;
  unit_rate: number; // paise
  amount_received?: number; // paise
  tds_deducted: number; // paise
  disallowed_amount: number; // paise
  claim_status: string;
  order_date?: string | null;
  disbursement_date?: string | null;
  notes?: string | null;
}

export interface AIRemittanceDraft {
  amount: number; // paise
  payment_method: string;
  remittance_date: string;
  talati_receipt_no: string;
  period_from?: string | null;
  period_to?: string | null;
  notes?: string | null;
}

export type AIActionType =
  | 'create_person'
  | 'create_work_and_payment'
  | 'create_work'
  | 'create_payment'
  | 'create_expense'
  | 'wallet_topup'
  | 'create_dept_order'
  | 'update_dept_order'
  | 'create_remittance';

export interface AIProposedAction {
  action_id: string;
  action_type: AIActionType;
  label: string;
  confirmed: boolean;
  confidence: number;
  display_rupees?: string | null;
  reasoning?: string | null;
  citizen_match?: AICitizenMatch | null;
  service_match?: AIServiceMatch | null;
  work_draft?: AIWorkDraft | null;
  payment_split?: AIPaymentSplit | null;
  work_id?: number | null;
  expense_draft?: AIExpenseDraft | null;
  wallet_topup_draft?: AIWalletTopupDraft | null;
  dept_order_draft?: AIDeptOrderDraft | null;
  remittance_draft?: AIRemittanceDraft | null;
  missing_fields: string[];
  warnings: AIWarning[];
}

export interface AIEntityReference {
  entity_type: 'citizen' | 'work' | 'payment' | 'expense' | 'wallet' | 'dept_order' | 'remittance' | 'rojmel';
  id?: number | null;
  label: string;
  route: string;
  subtitle?: string | null;
  amount_formatted?: string | null;
}

export interface AIQueryResult {
  answer: string;
  entities: AIEntityReference[];
  highlights: Record<string, string>;
  tools_used: string[];
}

export interface AIParseResponse {
  mode_requested: 'entry' | 'query' | 'auto';
  mode_resolved: 'entry' | 'query';
  intent?: string | null;
  confidence: number;
  summary: string;
  extracted_text?: string | null;
  actions: AIProposedAction[];
  query_result?: AIQueryResult | null;
  warnings: AIWarning[];
  missing_fields: string[];
  clarification_questions?: string[];
  provider: string;
}

export interface AICommitRequest {
  confirm_commit: boolean;
  acknowledge_warnings: boolean;
  actions: AIProposedAction[];
}

export interface AICommittedItem {
  action_id: string;
  action_type: string;
  person_id?: number | null;
  person_created: boolean;
  work_id?: number | null;
  token_no?: string | null;
  payment_id?: number | null;
  expense_id?: number | null;
  wallet_id?: number | null;
  dept_order_id?: number | null;
  remittance_id?: number | null;
  message: string;
}

export interface AICommitResponse {
  success: boolean;
  committed_count: number;
  items: AICommittedItem[];
  warnings: AIWarning[];
}
