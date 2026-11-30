import React, { useEffect, useMemo, useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  Search,
  Filter,
  Plus,
  Clock,
  ArrowUpRight,
  User,
  Printer,
  FileText,
  CreditCard,
  Landmark,
  Banknote,
  Smartphone,
  Sprout,
  Zap,
  Check,
  AlertTriangle,
  X,
} from 'lucide-react';
import { api, paymentsApi, expensesApi, peopleApi, formatINR, formatDate, rupeesToPaise } from '../api/client';
import { Citizen } from '../types';
import { useToast } from '../context/ToastContext';
import { Skeleton } from '../components/common/Skeleton';
import { Modal } from '../components/common/Modal';
import { Button } from '../components/common/Button';
import { Badge } from '../components/common/Badge';
import { Tabs } from '../components/common/Tabs';
import { Combobox } from '../components/common/FormControls';
import { EmptyState } from '../components/common/EmptyState';
import { ErrorState } from '../components/common/ErrorState';
import { Pagination } from '../components/common/Pagination';

const PAGE_SIZE = 25;

const INCOME_PRESETS = [
  { label: 'Walk-in Citizen', notes: 'Walk-in counter citizen service', icon: <User size={13} /> },
  { label: 'Photocopy / Xerox', notes: 'Document photocopy charges', icon: <Printer size={13} /> },
  { label: 'Printout / Scanning', notes: 'Online application printout & scan', icon: <FileText size={13} /> },
  { label: 'Lamination', notes: 'Certificate / Aadhaar card lamination', icon: <CreditCard size={13} /> },
  { label: 'CSC / Commission', notes: 'CSC / Digital Gujarat incentive commission', icon: <Landmark size={13} /> },
  { label: 'Certificate Typing', notes: 'Affidavit & revenue application typing fee', icon: <FileText size={13} /> },
  { label: 'Panchayat Share', notes: 'Gram Panchayat local revenue share', icon: <Landmark size={13} /> },
  { label: 'Miscellaneous', notes: 'General center cash receipt', icon: <Banknote size={13} /> },
];

const UDHAR_PRESETS = [
  { label: '7/12 & 8-A Nakal', notes: '7/12 land record copy fees pending', icon: <FileText size={13} /> },
  { label: 'Govt Scheme Form', notes: 'Online scheme application form fee', icon: <FileText size={13} /> },
  { label: 'Aadhaar / Voter ID', notes: 'Card download & PVC print charge', icon: <CreditCard size={13} /> },
  { label: 'iKhedut Scheme', notes: 'iKhedut subsidy application fee', icon: <Sprout size={13} /> },
  { label: 'Photocopy / Print', notes: 'Photocopies and document printouts', icon: <Printer size={13} /> },
  { label: 'Electricity / Bill', notes: 'Utility bill submission charge', icon: <Zap size={13} /> },
];

export const TransactionsPage: React.FC = () => {
  const [activeType, setActiveType] = useState<'all' | 'payment' | 'expense' | 'udhar'>('all');
  const [search, setSearch] = useState('');
  const [method, setMethod] = useState('');
  const [preset, setPreset] = useState('all');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [page, setPage] = useState(1);

  const [isReceiptModalOpen, setIsReceiptModalOpen] = useState(false);
  const [isExpenseModalOpen, setIsExpenseModalOpen] = useState(false);

  const [rcptSourceType, setRcptSourceType] = useState<'citizen' | 'other'>('citizen');
  const [rcptCitizenId, setRcptCitizenId] = useState<number | ''>('');
  const [rcptCustomSource, setRcptCustomSource] = useState('Walk-in Citizen');
  const [rcptAutoCreatePerson, setRcptAutoCreatePerson] = useState(false);
  const [rcptAmount, setRcptAmount] = useState('');
  const [rcptMethod, setRcptMethod] = useState('Cash');
  const [rcptRef, setRcptRef] = useState('');
  const [rcptNotes, setRcptNotes] = useState('');

  const [expTitle, setExpTitle] = useState('');
  const [expAmount, setExpAmount] = useState('');
  const [expCategory, setExpCategory] = useState('Paper & Stationery');
  const [expMethod, setExpMethod] = useState('Cash');
  const [expNotes, setExpNotes] = useState('');

  const toast = useToast();
  const queryClient = useQueryClient();

  const { data: searchResults, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['transactions', activeType, search, method, preset, dateFrom, dateTo],
    queryFn: async () => {
      let types = ['payment', 'expense'];
      if (activeType === 'payment') types = ['payment'];
      if (activeType === 'expense') types = ['expense'];
      if (activeType === 'udhar') types = ['payment'];

      const res = await api.get<{ results: { payments?: any[]; expenses?: any[] } }>('/search', {
        q: search || undefined,
        types,
        payment_method: activeType === 'udhar' ? 'Udhar' : method || undefined,
        preset: preset === 'all' ? undefined : preset,
        date_from: preset === 'custom' ? dateFrom : undefined,
        date_to: preset === 'custom' ? dateTo : undefined,
      });

      const combined: any[] = [];

      if (res.results.payments) {
        res.results.payments.forEach((p) => {
          if (activeType === 'udhar' && p.payment_method?.toLowerCase() !== 'udhar') return;
          combined.push({
            id: p.id,
            rawType: 'payment',
            type: p.payment_method?.toLowerCase() === 'udhar' ? 'Udhar' : 'Receipt',
            date: p.payment_date,
            time: p.payment_time,
            entity: p.person_name || 'Walk-in Citizen',
            work: p.work_title || 'General Flow',
            method: p.payment_method || 'Cash',
            reference: p.transaction_reference,
            amount: p.amount,
            notes: p.notes,
            is_income: p.payment_method?.toLowerCase() !== 'udhar',
          });
        });
      }

      if (res.results.expenses && activeType !== 'payment' && activeType !== 'udhar') {
        res.results.expenses.forEach((e) => {
          combined.push({
            id: e.id,
            rawType: 'expense',
            type: 'Expense',
            date: e.expense_date,
            time: e.expense_time,
            entity: e.paid_to || 'Center Vendor',
            work: e.title,
            method: e.payment_method || 'Cash',
            reference: e.receipt_number,
            amount: e.amount,
            notes: e.category,
            is_income: false,
          });
        });
      }

      combined.sort((a, b) => {
        const da = new Date(`${a.date}T${a.time || '00:00:00'}`).getTime();
        const db = new Date(`${b.date}T${b.time || '00:00:00'}`).getTime();
        return db - da;
      });

      return combined;
    },
    placeholderData: (previousData) => previousData,
  });

  useEffect(() => {
    setPage(1);
  }, [activeType, search, method, preset, dateFrom, dateTo]);

  const transactions = searchResults || [];
  const paginatedTx = useMemo(() => {
    const start = (page - 1) * PAGE_SIZE;
    return transactions.slice(start, start + PAGE_SIZE);
  }, [transactions, page]);

  const totalInflows = transactions.filter((t) => t.is_income).reduce((acc, t) => acc + (t.amount || 0), 0);
  const totalOutflows = transactions.filter((t) => !t.is_income && t.type !== 'Udhar').reduce((acc, t) => acc + (t.amount || 0), 0);
  const totalUdhar = transactions.filter((t) => t.type === 'Udhar').reduce((acc, t) => acc + (t.amount || 0), 0);
  const netBalance = totalInflows - totalOutflows;

  const activeFilterCount = (method ? 1 : 0) + (preset !== 'all' ? 1 : 0);

  const { data: citizens = [] } = useQuery({
    queryKey: ['citizens-list'],
    queryFn: () => peopleApi.getAll(),
  });

  const citizenOptions = useMemo(
    () =>
      citizens.map((c) => ({
        value: c.id,
        label: c.name,
        sublabel: [c.village, c.phone, c.total_pending ? `Udhar ${formatINR(c.total_pending)}` : '']
          .filter(Boolean)
          .join(' • '),
        keywords: `${c.name} ${c.phone || ''} ${c.village || ''}`,
      })),
    [citizens]
  );

  const resetReceiptForm = () => {
    setRcptSourceType('citizen');
    setRcptCitizenId('');
    setRcptCustomSource('Walk-in Citizen');
    setRcptAutoCreatePerson(false);
    setRcptAmount('');
    setRcptMethod('Cash');
    setRcptRef('');
    setRcptNotes('');
  };

  const createReceiptMutation = useMutation({
    mutationFn: async () => {
      const numAmt = parseFloat(rcptAmount);
      if (isNaN(numAmt) || numAmt <= 0) throw new Error('Please enter a valid amount in rupees.');

      const isCitizenMode = rcptSourceType === 'citizen';
      const isUdhar = rcptMethod === 'Udhar';

      if (isUdhar && !isCitizenMode && !rcptAutoCreatePerson && !rcptCitizenId) {
        throw new Error('Udhar credit must be linked to a citizen. Select a registered citizen or enable Register as New Citizen.');
      }
      if (isCitizenMode && !rcptCitizenId) throw new Error('Please select a registered citizen.');
      if (!isCitizenMode && !rcptCustomSource.trim()) throw new Error('Please enter a citizen name or income source.');

      const selected = isCitizenMode ? citizens.find((c) => c.id === rcptCitizenId) : null;
      const personName = isCitizenMode ? selected?.name : rcptCustomSource.trim();

      return paymentsApi.create({
        person_id: isCitizenMode ? Number(rcptCitizenId) : undefined,
        person_name: personName,
        auto_create_person: !isCitizenMode && (rcptAutoCreatePerson || isUdhar),
        amount: rupeesToPaise(rcptAmount),
        payment_method: rcptMethod,
        transaction_reference: rcptRef.trim() || undefined,
        payment_date: new Date().toISOString().split('T')[0],
        payment_time: new Date().toLocaleTimeString('en-GB', { hour12: false }),
        notes: rcptNotes.trim() || undefined,
      });
    },
    onSuccess: () => {
      toast.success(rcptMethod === 'Udhar' ? 'Udhar credit recorded to citizen khata.' : 'Receipt recorded successfully.');
      queryClient.invalidateQueries({ queryKey: ['transactions'] });
      queryClient.invalidateQueries({ queryKey: ['citizens'] });
      queryClient.invalidateQueries({ queryKey: ['citizens-list'] });
      queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      queryClient.invalidateQueries({ queryKey: ['rojmel'] });
      setIsReceiptModalOpen(false);
      resetReceiptForm();
    },
    onError: (err: any) => toast.error(err.message || 'Failed to record transaction'),
  });

  const createExpenseMutation = useMutation({
    mutationFn: async () => {
      if (!expTitle || !expAmount) throw new Error('Title and amount are required.');
      return expensesApi.create({
        title: expTitle,
        category: expCategory,
        category_name: expCategory,
        amount: rupeesToPaise(expAmount),
        payment_method: expMethod,
        notes: expNotes,
      });
    },
    onSuccess: () => {
      toast.success('Expense recorded successfully.');
      queryClient.invalidateQueries({ queryKey: ['transactions'] });
      queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      queryClient.invalidateQueries({ queryKey: ['rojmel'] });
      setIsExpenseModalOpen(false);
      setExpTitle('');
      setExpAmount('');
      setExpNotes('');
    },
    onError: (err: any) => toast.error(err.message || 'Failed to record expense'),
  });

  const selectedCitizen = rcptCitizenId ? citizens.find((c: Citizen) => c.id === rcptCitizenId) : null;

  return (
    <>
      <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px', marginBottom: '16px', flexWrap: 'wrap' }}>
        <Button
          id="btn-add-pay-top"
          variant="primary"
          size="sm"
          icon={<Plus size={14} strokeWidth={2.25} />}
          onClick={() => {
            resetReceiptForm();
            setRcptMethod('Cash');
            setIsReceiptModalOpen(true);
          }}
        >
          Record Receipt (આવક)
        </Button>

        <Button
          id="btn-add-udhar-top"
          variant="secondary"
          size="sm"
          icon={<Clock size={14} />}
          onClick={() => {
            resetReceiptForm();
            setRcptMethod('Udhar');
            setRcptSourceType('citizen');
            setIsReceiptModalOpen(true);
          }}
          style={{ color: 'var(--warning-text)', borderColor: 'var(--warning-border)' }}
        >
          Record Udhar (ઉધાર આપો)
        </Button>

        <Button
          id="btn-add-exp-top"
          variant="secondary"
          size="sm"
          icon={<ArrowUpRight size={14} />}
          onClick={() => setIsExpenseModalOpen(true)}
          style={{ color: 'var(--expense-text)', borderColor: 'var(--expense-border)' }}
        >
          Record Expense (જાવક)
        </Button>
      </div>

      <div className="card" style={{ marginBottom: '20px' }}>
        <div className="card-body">
          <Tabs
            ariaLabel="Transaction type filter"
            value={activeType}
            onChange={setActiveType}
            options={[
              { value: 'all', label: 'All Cash Flow' },
              { value: 'payment', label: 'Receipts (આવક)' },
              { value: 'expense', label: 'Expenses (જાવક)' },
              { value: 'udhar', label: 'Udhar (ઉધાર)' },
            ]}
          />

          <div style={{ display: 'flex', gap: '10px', alignItems: 'center', marginTop: '12px' }}>
            <div style={{ position: 'relative', flex: 1 }}>
              <Search
                size={15}
                style={{ position: 'absolute', left: '12px', top: '50%', transform: 'translateY(-50%)', color: 'var(--text-subtle)', pointerEvents: 'none' }}
              />
              <input
                type="text"
                id="filter-query"
                aria-label="Search transactions"
                className="form-control"
                placeholder="Search citizen, vendor, receipt no, details..."
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                style={{ paddingLeft: '36px', paddingRight: search ? '36px' : '12px' }}
              />
              {search && (
                <button
                  type="button"
                  aria-label="Clear search"
                  onClick={() => setSearch('')}
                  className="btn btn-ghost btn-icon"
                  style={{ position: 'absolute', right: '4px', top: '50%', transform: 'translateY(-50%)', width: '30px', minWidth: '30px', height: '30px', minHeight: '30px' }}
                >
                  <X size={14} />
                </button>
              )}
            </div>
            <Button
              variant={filtersOpen || activeFilterCount > 0 ? 'primary' : 'secondary'}
              size="sm"
              className="trans-filter-toggle-btn"
              icon={<Filter size={14} />}
              onClick={() => setFiltersOpen(!filtersOpen)}
              aria-expanded={filtersOpen}
            >
              <span>Filters{activeFilterCount > 0 ? ` (${activeFilterCount})` : ''}</span>
            </Button>
          </div>

          {filtersOpen && (
            <div style={{ marginTop: '14px', borderTop: '1px solid var(--border-subtle)', paddingTop: '14px' }}>
              <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(180px, 1fr))', gap: '12px', alignItems: 'end' }}>
                <div className="form-group" style={{ marginBottom: 0 }}>
                  <label className="form-label" htmlFor="tx-method-filter">
                    Payment Method
                  </label>
                  <select id="tx-method-filter" className="form-select" value={method} onChange={(e) => setMethod(e.target.value)}>
                    <option value="">All Methods</option>
                    <option value="Cash">Cash (રોકડ)</option>
                    <option value="UPI">UPI (Google Pay / PhonePe)</option>
                    <option value="Online">Online / Portal</option>
                    <option value="Udhar">Udhar (બાકી)</option>
                    <option value="Bank Transfer">Bank Transfer</option>
                  </select>
                </div>
                <div className="form-group" style={{ marginBottom: 0 }}>
                  <label className="form-label" htmlFor="tx-preset-filter">
                    Date Filter
                  </label>
                  <select id="tx-preset-filter" className="form-select" value={preset} onChange={(e) => setPreset(e.target.value)}>
                    <option value="all">All Dates</option>
                    <option value="today">Today</option>
                    <option value="yesterday">Yesterday</option>
                    <option value="this_week">This Week</option>
                    <option value="this_month">This Month</option>
                    <option value="this_year">This Year</option>
                    <option value="custom">Custom Range</option>
                  </select>
                </div>
                {preset === 'custom' && (
                  <>
                    <div className="form-group" style={{ marginBottom: 0 }}>
                      <label className="form-label" htmlFor="tx-date-from">
                        From
                      </label>
                      <input
                        id="tx-date-from"
                        type="date"
                        className="form-control font-tabular"
                        value={dateFrom}
                        onChange={(e) => setDateFrom(e.target.value)}
                      />
                    </div>
                    <div className="form-group" style={{ marginBottom: 0 }}>
                      <label className="form-label" htmlFor="tx-date-to">
                        To
                      </label>
                      <input
                        id="tx-date-to"
                        type="date"
                        className="form-control font-tabular"
                        value={dateTo}
                        onChange={(e) => setDateTo(e.target.value)}
                      />
                    </div>
                  </>
                )}
                <div>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => {
                      setSearch('');
                      setMethod('');
                      setPreset('all');
                      setDateFrom('');
                      setDateTo('');
                    }}
                  >
                    Reset Filters
                  </Button>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>

      {isError && transactions.length === 0 ? (
        <ErrorState
          title="Could not load transactions"
          message={(error as Error)?.message || 'Check your server connection and retry.'}
          onRetry={() => refetch()}
        />
      ) : (
        <div className="card">
          <div className="card-header">
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <h2 className="card-title">Ledger Journal</h2>
              <Badge tone="neutral" shape="tag" className="font-tabular">
                <span id="trans-count-badge">{transactions.length} Entries</span>
              </Badge>
            </div>
            <div>
              {activeType === 'udhar' ? (
                <Badge tone="warning" shape="tag" className="font-tabular">
                  <span id="trans-udhar-badge">Total Udhar: {formatINR(totalUdhar)}</span>
                </Badge>
              ) : (
                <Badge tone={netBalance >= 0 ? 'revenue' : 'expense'} shape="tag" className="font-tabular">
                  <span id="trans-net-badge">Net Surplus: {formatINR(netBalance)}</span>
                </Badge>
              )}
            </div>
          </div>

          <div className="table-container hide-on-mobile">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col" style={{ width: '130px' }}>Date / Time</th>
                  <th scope="col" style={{ width: '110px' }}>Type</th>
                  <th scope="col" style={{ minWidth: '180px' }}>Beneficiary / Vendor</th>
                  <th scope="col" style={{ minWidth: '200px' }}>Description &amp; Category</th>
                  <th scope="col" style={{ width: '120px' }}>Method</th>
                  <th scope="col" style={{ width: '120px', textAlign: 'right' }}>Amount (₹)</th>
                </tr>
              </thead>
              <tbody id="transactions-table-body">
                {isLoading && transactions.length === 0 ? (
                  Array.from({ length: 6 }).map((_, rIdx) => (
                    <tr key={rIdx} className="skeleton-row" aria-hidden="true">
                      <td><Skeleton width="85px" height="14px" variant="text" /></td>
                      <td><Skeleton width="75px" height="22px" variant="rounded" /></td>
                      <td><Skeleton width="140px" height="14px" variant="text" /></td>
                      <td><Skeleton width="160px" height="14px" variant="text" /></td>
                      <td><Skeleton width="70px" height="22px" variant="rounded" /></td>
                      <td><Skeleton width="75px" height="14px" variant="text" style={{ marginLeft: 'auto' }} /></td>
                    </tr>
                  ))
                ) : paginatedTx.length === 0 ? (
                  <tr>
                    <td colSpan={6} style={{ padding: 0 }}>
                      <EmptyState
                        title="No transactions found"
                        description="Try clearing your search or date filters, or record a new entry."
                        actionText="Record Receipt"
                        onAction={() => {
                          resetReceiptForm();
                          setIsReceiptModalOpen(true);
                        }}
                      />
                    </td>
                  </tr>
                ) : (
                  paginatedTx.map((t, idx) => {
                    const isExp = t.rawType === 'expense';
                    const isUdh = t.type === 'Udhar';

                    return (
                      <tr key={`${t.rawType}-${t.id}-${idx}`}>
                        <td style={{ whiteSpace: 'nowrap' }}>
                          <div className="font-tabular" style={{ fontSize: 'var(--text-small)', fontWeight: 600 }}>
                            {formatDate(t.date)}
                          </div>
                          {t.time && (
                            <div className="font-tabular" style={{ fontSize: 'var(--text-caption)', color: 'var(--text-muted)' }}>
                              {t.time}
                            </div>
                          )}
                        </td>
                        <td style={{ whiteSpace: 'nowrap' }}>
                          <Badge tone={isExp ? 'expense' : isUdh ? 'warning' : 'revenue'} dot>
                            {t.type}
                          </Badge>
                        </td>
                        <td>
                          <div style={{ fontWeight: 600, fontSize: 'var(--text-small)' }}>{t.entity}</div>
                          {t.reference && (
                            <div className="font-mono" style={{ fontSize: 'var(--text-caption)', color: 'var(--text-muted)' }}>
                              Ref: {t.reference}
                            </div>
                          )}
                        </td>
                        <td>
                          <div style={{ fontSize: 'var(--text-small)', color: 'var(--text-secondary)' }}>{t.work}</div>
                          {t.notes && <div style={{ fontSize: 'var(--text-caption)', color: 'var(--text-muted)' }}>{t.notes}</div>}
                        </td>
                        <td>
                          <Badge tone="neutral" shape="tag">
                            {t.method}
                          </Badge>
                        </td>
                        <td
                          className="font-tabular"
                          style={{
                            textAlign: 'right',
                            fontWeight: 700,
                            color: isExp ? 'var(--expense-text)' : isUdh ? 'var(--warning-text)' : 'var(--revenue-text)',
                            whiteSpace: 'nowrap',
                          }}
                        >
                          {isExp ? `-${formatINR(t.amount)}` : isUdh ? formatINR(t.amount) : `+${formatINR(t.amount)}`}
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>

          <div className="mobile-card-list show-on-mobile-only" style={{ padding: '12px' }}>
            {isLoading && transactions.length === 0 ? (
              Array.from({ length: 4 }).map((_, i) => (
                <div className="mobile-card" key={i} style={{ minHeight: '100px' }} aria-hidden="true">
                  <Skeleton width="70%" height="16px" variant="text" />
                  <Skeleton width="50%" height="13px" variant="text" />
                </div>
              ))
            ) : paginatedTx.length === 0 ? (
              <EmptyState title="No transactions found" description="Adjust filters or record a new receipt or expense." />
            ) : (
              paginatedTx.map((t, idx) => (
                <div className="mobile-card" key={`${t.rawType}-${t.id}-${idx}`}>
                  <div className="mobile-card-header">
                    <div className="mobile-card-title-group">
                      <div className="mobile-card-title">{t.entity}</div>
                      <div className="mobile-card-subtitle font-tabular">
                        {formatDate(t.date)} • {t.method}
                      </div>
                    </div>
                    <Badge tone={t.rawType === 'expense' ? 'expense' : t.type === 'Udhar' ? 'warning' : 'revenue'} dot>
                      {t.type}
                    </Badge>
                  </div>
                  <div className="mobile-card-body">
                    <div style={{ fontSize: 'var(--text-small)', color: 'var(--text-primary)' }}>{t.work}</div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginTop: '4px' }}>
                      <span style={{ fontSize: 'var(--text-caption)', color: 'var(--text-muted)' }}>{t.notes || '—'}</span>
                      <span
                        className="font-tabular"
                        style={{
                          fontWeight: 700,
                          fontSize: '1rem',
                          color: t.rawType === 'expense' ? 'var(--expense-text)' : t.type === 'Udhar' ? 'var(--warning-text)' : 'var(--revenue-text)',
                        }}
                      >
                        {t.rawType === 'expense' ? `-${formatINR(t.amount)}` : t.type === 'Udhar' ? formatINR(t.amount) : `+${formatINR(t.amount)}`}
                      </span>
                    </div>
                  </div>
                </div>
              ))
            )}
          </div>

          <Pagination page={page} pageSize={PAGE_SIZE} totalItems={transactions.length} onPageChange={setPage} />
        </div>
      )}

      {/* Record Receipt / Udhar Modal */}
      <Modal
        isOpen={isReceiptModalOpen}
        onClose={() => {
          setIsReceiptModalOpen(false);
          resetReceiptForm();
        }}
        title={rcptMethod === 'Udhar' ? 'Record Direct Udhar Credit (ઉધાર નોંધણી)' : 'Record Direct Receipt (આવક પાવતી)'}
        subtitle={rcptMethod === 'Udhar' ? 'Village Resident Credit & Outstanding Ledger' : 'e-Gram Center Revenue & Citizen Fee Ledger'}
        size="md"
        footer={
          <>
            <Button
              variant="secondary"
              onClick={() => {
                setIsReceiptModalOpen(false);
                resetReceiptForm();
              }}
            >
              Cancel
            </Button>
            <Button type="submit" form="record-receipt-form" variant="primary" loading={createReceiptMutation.isPending}>
              {rcptMethod === 'Udhar' ? 'Save Udhar (ઉધાર નોંધો)' : 'Save Receipt (આવક)'}
            </Button>
          </>
        }
      >
        <form
          id="record-receipt-form"
          onSubmit={(e) => {
            e.preventDefault();
            createReceiptMutation.mutate();
          }}
          style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}
        >
          <div>
            <span className="form-label">Income Payer / Category *</span>
            <Tabs
              ariaLabel="Payer source type"
              value={rcptSourceType}
              onChange={setRcptSourceType}
              options={[
                { value: 'citizen', label: 'Registered Citizen (નાગરિક)', icon: <User size={14} /> },
                { value: 'other', label: 'Walk-in / Other (અન્ય આવક)', icon: <FileText size={14} /> },
              ]}
            />
          </div>

          {rcptSourceType === 'citizen' ? (
            <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-subtle)', borderRadius: 'var(--radius-sm)', padding: '12px' }}>
              <Combobox
                label="Select Citizen from Village Registry"
                placeholder="Search name, mobile, or village..."
                options={citizenOptions}
                value={rcptCitizenId}
                onChange={(val) => setRcptCitizenId(val === '' ? '' : Number(val))}
                required
              />

              {selectedCitizen && (
                <div
                  style={{
                    background: 'var(--bg-surface)',
                    border: '1px solid var(--border-default)',
                    borderRadius: 'var(--radius-xs)',
                    padding: '10px 12px',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: '8px',
                  }}
                >
                  <div style={{ minWidth: 0 }}>
                    <div style={{ fontWeight: 600, fontSize: 'var(--text-small)', color: 'var(--text-primary)' }}>
                      {selectedCitizen.name}
                    </div>
                    <div style={{ fontSize: 'var(--text-caption)', color: 'var(--text-muted)' }}>
                      {selectedCitizen.village || 'Pali'} {selectedCitizen.phone ? `• ${selectedCitizen.phone}` : ''}
                    </div>
                  </div>
                  {selectedCitizen.total_pending && selectedCitizen.total_pending > 0 ? (
                    <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
                      <Badge tone="warning" shape="tag" className="font-tabular">
                        Udhar: {formatINR(selectedCitizen.total_pending)}
                      </Badge>
                      {rcptMethod !== 'Udhar' && (
                        <Button
                          size="sm"
                          variant="success"
                          onClick={() => {
                            setRcptAmount(String(((selectedCitizen.total_pending || 0) / 100).toFixed(0)));
                            setRcptNotes(`Udhar settlement for ${selectedCitizen.name}`);
                          }}
                        >
                          Settle
                        </Button>
                      )}
                    </div>
                  ) : (
                    <Badge tone="revenue" shape="tag">
                      <Check size={12} /> No Udhar
                    </Badge>
                  )}
                </div>
              )}
            </div>
          ) : (
            <div style={{ background: 'var(--bg-elevated)', border: '1px solid var(--border-subtle)', borderRadius: 'var(--radius-sm)', padding: '12px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
              <div>
                <span className="form-label">Quick Presets (વારંવાર વપરાતી આવક)</span>
                <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                  {INCOME_PRESETS.map((p) => {
                    const isSelected = rcptCustomSource === p.label;
                    return (
                      <button
                        key={p.label}
                        type="button"
                        onClick={() => {
                          setRcptCustomSource(p.label);
                          if (!rcptNotes || INCOME_PRESETS.some((ip) => ip.notes === rcptNotes)) {
                            setRcptNotes(p.notes);
                          }
                        }}
                        className={isSelected ? 'btn btn-primary btn-sm' : 'btn btn-secondary btn-sm'}
                        style={{ minHeight: '30px', fontSize: 'var(--text-caption)' }}
                      >
                        {p.icon}
                        <span>{p.label}</span>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="form-group" style={{ marginBottom: 0 }}>
                <label className="form-label" htmlFor="rcpt-custom-src">
                  Citizen Name or Income Source *
                </label>
                <input
                  id="rcpt-custom-src"
                  type="text"
                  className="form-control"
                  value={rcptCustomSource}
                  onChange={(e) => setRcptCustomSource(e.target.value)}
                  required
                />
              </div>

              <label style={{ display: 'flex', alignItems: 'center', gap: '8px', cursor: 'pointer', fontSize: 'var(--text-caption)', color: 'var(--text-secondary)' }}>
                <input
                  type="checkbox"
                  checked={rcptAutoCreatePerson}
                  onChange={(e) => setRcptAutoCreatePerson(e.target.checked)}
                />
                <span>Register as new Citizen in Khata Directory</span>
              </label>
            </div>
          )}

          <div>
            <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '6px' }}>
              <label className="form-label" htmlFor="rcpt-amount-input" style={{ marginBottom: 0 }}>
                Receipt Amount (રકમ ₹) *
              </label>
              {rcptAmount && !isNaN(parseFloat(rcptAmount)) && parseFloat(rcptAmount) > 0 && (
                <span className="font-tabular" style={{ color: 'var(--revenue-text)', fontWeight: 700, fontSize: 'var(--text-label)' }}>
                  {formatINR(rupeesToPaise(rcptAmount))}
                </span>
              )}
            </div>
            <div style={{ position: 'relative' }}>
              <span style={{ position: 'absolute', left: '12px', top: '50%', transform: 'translateY(-50%)', fontWeight: 700, color: 'var(--text-muted)' }}>
                ₹
              </span>
              <input
                id="rcpt-amount-input"
                type="number"
                step="any"
                min="1"
                className="form-control font-tabular"
                placeholder="0.00"
                value={rcptAmount}
                onChange={(e) => setRcptAmount(e.target.value)}
                required
                style={{ paddingLeft: '28px', fontWeight: 700 }}
              />
            </div>

            <div style={{ display: 'flex', gap: '6px', marginTop: '8px', flexWrap: 'wrap' }}>
              {[10, 20, 50, 100, 200, 500].map((amt) => (
                <button
                  key={amt}
                  type="button"
                  className="btn btn-secondary btn-sm font-tabular"
                  onClick={() => setRcptAmount(String((parseFloat(rcptAmount) || 0) + amt))}
                >
                  +₹{amt}
                </button>
              ))}
              {rcptAmount && (
                <button type="button" className="btn btn-ghost btn-sm" onClick={() => setRcptAmount('')}>
                  Clear
                </button>
              )}
            </div>
          </div>

          <div>
            <span className="form-label">Payment / Credit Mode (ચુકવણી પદ્ધતિ) *</span>
            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(4, 1fr)', gap: '8px' }}>
              {[
                { id: 'Cash', label: 'Cash', icon: <Banknote size={16} /> },
                { id: 'UPI', label: 'UPI / QR', icon: <Smartphone size={16} /> },
                { id: 'Bank Transfer', label: 'Bank', icon: <Landmark size={16} /> },
                { id: 'Udhar', label: 'Udhar', icon: <Clock size={16} /> },
              ].map((m) => {
                const isSelected = rcptMethod === m.id;
                const isUdharMode = m.id === 'Udhar';
                return (
                  <button
                    key={m.id}
                    type="button"
                    onClick={() => {
                      setRcptMethod(m.id);
                      if (isUdharMode && rcptSourceType === 'other') setRcptAutoCreatePerson(true);
                    }}
                    style={{
                      padding: '10px 6px',
                      borderRadius: 'var(--radius-sm)',
                      background: isSelected ? (isUdharMode ? 'var(--warning-subtle)' : 'var(--revenue-subtle)') : 'var(--bg-elevated)',
                      border: `1px solid ${isSelected ? (isUdharMode ? 'var(--warning-solid)' : 'var(--revenue-solid)') : 'var(--border-default)'}`,
                      color: isSelected ? (isUdharMode ? 'var(--warning-text)' : 'var(--revenue-text)') : 'var(--text-secondary)',
                      fontSize: 'var(--text-label)',
                      fontWeight: isSelected ? 700 : 500,
                      cursor: 'pointer',
                      display: 'flex',
                      flexDirection: 'column',
                      alignItems: 'center',
                      gap: '4px',
                    }}
                  >
                    {m.icon}
                    <span>{m.label}</span>
                  </button>
                );
              })}
            </div>
          </div>

          {rcptMethod === 'Udhar' && (
            <>
              <div
                role="status"
                style={{
                  background: 'var(--warning-subtle)',
                  border: '1px solid var(--warning-border)',
                  borderRadius: 'var(--radius-sm)',
                  padding: '10px 12px',
                  display: 'flex',
                  alignItems: 'center',
                  gap: '10px',
                  fontSize: 'var(--text-caption)',
                  color: 'var(--text-primary)',
                }}
              >
                <AlertTriangle size={18} style={{ color: 'var(--warning-text)', flexShrink: 0 }} />
                <span>Adds to citizen Udhar Khata. Cash drawer is unchanged until settled.</span>
              </div>
              <div style={{ display: 'flex', gap: '6px', flexWrap: 'wrap' }}>
                {UDHAR_PRESETS.map((p) => (
                  <button
                    key={p.label}
                    type="button"
                    onClick={() => setRcptNotes(p.notes)}
                    className={rcptNotes === p.notes ? 'btn btn-primary btn-sm' : 'btn btn-secondary btn-sm'}
                    style={{ minHeight: '30px', fontSize: 'var(--text-caption)' }}
                  >
                    {p.icon}
                    <span>{p.label}</span>
                  </button>
                ))}
              </div>
            </>
          )}

          {rcptMethod !== 'Cash' && rcptMethod !== 'Udhar' && (
            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label" htmlFor="rcpt-ref-input">
                Reference / UTR No. (optional)
              </label>
              <input
                id="rcpt-ref-input"
                type="text"
                className="form-control font-mono"
                placeholder="e.g. UPI Ref / UTR"
                value={rcptRef}
                onChange={(e) => setRcptRef(e.target.value)}
              />
            </div>
          )}

          <div className="form-group" style={{ marginBottom: 0 }}>
            <label className="form-label" htmlFor="rcpt-notes-input">
              Details / Purpose (વિગત / હેતુ)
            </label>
            <input
              id="rcpt-notes-input"
              type="text"
              className="form-control"
              placeholder="e.g. 7/12 Land record fee, 5 Xerox copies..."
              value={rcptNotes}
              onChange={(e) => setRcptNotes(e.target.value)}
            />
          </div>
        </form>
      </Modal>

      {/* Record Expense Modal */}
      <Modal
        isOpen={isExpenseModalOpen}
        onClose={() => setIsExpenseModalOpen(false)}
        title="Record Center Expense (જાવક ખર્ચ)"
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setIsExpenseModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" form="record-expense-form" variant="danger" loading={createExpenseMutation.isPending}>
              Record Expense
            </Button>
          </>
        }
      >
        <form
          id="record-expense-form"
          onSubmit={(e) => {
            e.preventDefault();
            createExpenseMutation.mutate();
          }}
        >
          <div className="form-group">
            <label className="form-label" htmlFor="exp-title-input">
              Expense Description *
            </label>
            <input
              id="exp-title-input"
              type="text"
              className="form-control"
              placeholder="e.g. A4 Paper Rim, Toner Refill, Broadband"
              value={expTitle}
              onChange={(e) => setExpTitle(e.target.value)}
              required
            />
          </div>
          <div className="form-row">
            <div className="form-group">
              <label className="form-label" htmlFor="exp-amt-input">
                Amount (₹) *
              </label>
              <input
                id="exp-amt-input"
                type="number"
                className="form-control font-tabular"
                placeholder="e.g. 280"
                value={expAmount}
                onChange={(e) => setExpAmount(e.target.value)}
                required
                min="1"
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="exp-cat-select">
                Category
              </label>
              <select id="exp-cat-select" className="form-select" value={expCategory} onChange={(e) => setExpCategory(e.target.value)}>
                <option value="Paper & Stationery">Paper &amp; Stationery</option>
                <option value="Printer & Toner">Printer &amp; Toner</option>
                <option value="Broadband & Internet">Broadband &amp; Internet</option>
                <option value="Electricity & Utilities">Electricity &amp; Utilities</option>
                <option value="Hardware Maintenance">Hardware Maintenance</option>
                <option value="Tea & Office Refreshment">Tea &amp; Office</option>
                <option value="Travel & Misc">Travel &amp; Misc</option>
              </select>
            </div>
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="exp-method-select">
              Payment Method
            </label>
            <select id="exp-method-select" className="form-select" value={expMethod} onChange={(e) => setExpMethod(e.target.value)}>
              <option value="Cash">Cash (રોકડ Drawer)</option>
              <option value="UPI">UPI</option>
              <option value="Bank Transfer">Bank Transfer</option>
            </select>
          </div>
          <div className="form-group" style={{ marginBottom: 0 }}>
            <label className="form-label" htmlFor="exp-notes-input">
              Vendor / Bill Notes
            </label>
            <input
              id="exp-notes-input"
              type="text"
              className="form-control"
              placeholder="e.g. Gayatri Stationery, Bill #102"
              value={expNotes}
              onChange={(e) => setExpNotes(e.target.value)}
            />
          </div>
        </form>
      </Modal>
    </>
  );
};
export default TransactionsPage;
