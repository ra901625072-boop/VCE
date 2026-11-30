import React, { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  Landmark,
  Lock,
  Printer,
  AlertCircle,
  CheckCircle2,
  ArrowDownLeft,
  ArrowUpRight,
} from 'lucide-react';
import { vceApi, formatINR, getTodayDateStr, rupeesToPaise } from '../api/client';
import { RojmelData } from '../types';
import { useToast } from '../context/ToastContext';
import { RojmelSkeleton } from '../components/common/PageSkeletons';
import { StatCard } from '../components/common/StatCard';
import { Modal } from '../components/common/Modal';
import { Button } from '../components/common/Button';
import { Badge } from '../components/common/Badge';
import { Tabs } from '../components/common/Tabs';
import { EmptyState } from '../components/common/EmptyState';
import { ErrorState } from '../components/common/ErrorState';

export const DailyRojmelPage: React.FC = () => {
  const [targetDate, setTargetDate] = useState<string>(getTodayDateStr());
  const [mobileTab, setMobileTab] = useState<'aavak' | 'javak'>('aavak');

  const [isDayCloseOpen, setIsDayCloseOpen] = useState(false);
  const [isRemitOpen, setIsRemitOpen] = useState(false);

  const [closingCashInput, setClosingCashInput] = useState('');
  const [closeNotes, setCloseNotes] = useState('');

  const [remitAmount, setRemitAmount] = useState('');
  const [remitMode, setRemitMode] = useState('UPI');
  const [remitRef, setRemitRef] = useState('');

  const toast = useToast();
  const queryClient = useQueryClient();

  const { data: rojmel, isLoading, isError, error, refetch } = useQuery<RojmelData>({
    queryKey: ['rojmel', targetDate],
    queryFn: () => vceApi.getRojmel(targetDate),
    placeholderData: (previousData) => previousData,
  });

  const { data: profile } = useQuery({
    queryKey: ['vce-profile'],
    queryFn: () => vceApi.getProfile(),
  });

  const closeDayMutation = useMutation({
    mutationFn: async () => {
      if (!closingCashInput) throw new Error('Closing cash amount is required.');
      return vceApi.closeDay({
        target_date: targetDate,
        closing_drawer_cash: rupeesToPaise(closingCashInput),
        notes: closeNotes,
      });
    },
    onSuccess: () => {
      toast.success('Rojmel Daybook closed and reconciled.');
      queryClient.invalidateQueries({ queryKey: ['rojmel', targetDate] });
      setIsDayCloseOpen(false);
    },
    onError: (err: any) => toast.error(err.message || 'Failed to close day'),
  });

  const createRemitMutation = useMutation({
    mutationFn: async () => {
      if (!remitAmount) throw new Error('Remittance amount is required.');
      return vceApi.createRemittance({
        amount: rupeesToPaise(remitAmount),
        payment_mode: remitMode,
        reference: remitRef,
        notes: `Gram Panchayat revenue remittance for ${targetDate}`,
      });
    },
    onSuccess: () => {
      toast.success('Remittance recorded successfully.');
      queryClient.invalidateQueries({ queryKey: ['rojmel', targetDate] });
      setIsRemitOpen(false);
      setRemitAmount('');
      setRemitRef('');
    },
    onError: (err: any) => toast.error(err.message || 'Failed to record remittance'),
  });

  const r = (rojmel as any) || {};

  const openingDrawerCash = r.opening_drawer_cash ?? r.opening_cash ?? 0;
  const openingBankBalance = r.opening_bank_balance ?? r.opening_bank ?? 0;
  const totalAavak = r.total_aavak ?? 0;
  const totalJavak = r.total_javak ?? 0;
  const aavakCash = r.aavak_cash ?? r.today_citizen_cash ?? 0;
  const aavakUpi = r.aavak_upi ?? r.today_citizen_upi ?? 0;
  const javakCash = r.javak_cash ?? r.today_expenses_cash ?? 0;
  const javakUpi = r.javak_upi ?? r.today_expenses_online ?? 0;
  const closingDrawerCash = r.closing_drawer_cash ?? r.closing_cash ?? 0;
  const closingBankBalance = r.closing_bank_balance ?? r.closing_bank ?? 0;
  const isDayClosed = Boolean(r.is_day_closed || r.day_close_info?.is_locked);

  const aavakList =
    r.aavak_entries && r.aavak_entries.length > 0
      ? r.aavak_entries
      : r.entries && r.entries.length > 0
      ? r.entries.filter((e: any) => e.type === 'aavak')
      : r.inflows || [];

  const javakList =
    r.javak_entries && r.javak_entries.length > 0
      ? r.javak_entries
      : r.entries && r.entries.length > 0
      ? r.entries.filter((e: any) => e.type === 'javak')
      : r.outflows || [];

  const isDeficit = closingDrawerCash < 0;

  const formatEntryTime = (item: any) =>
    item.time ||
    (item.created_at
      ? new Date(item.created_at).toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit' })
      : '—');

  return (
    <>
      <div
        style={{
          display: 'flex',
          flexWrap: 'wrap',
          alignItems: 'center',
          justifyContent: 'space-between',
          gap: '12px',
          marginBottom: '20px',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
          <label htmlFor="rojmel-date-picker" style={{ fontSize: 'var(--text-small)', fontWeight: 600, color: 'var(--text-secondary)' }}>
            Select Date:
          </label>
          <input
            type="date"
            id="rojmel-date-picker"
            className="form-control font-tabular"
            value={targetDate}
            onChange={(e) => setTargetDate(e.target.value)}
            style={{ width: '150px', fontWeight: 600 }}
          />
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
          <Button
            id="btn-open-remit-modal"
            variant="secondary"
            size="sm"
            icon={<Landmark size={14} />}
            onClick={() => setIsRemitOpen(true)}
            style={{ color: 'var(--accent-text)' }}
          >
            Remit GP
          </Button>

          {!isDayClosed ? (
            <Button
              id="btn-open-day-close"
              variant="primary"
              size="sm"
              icon={<Lock size={14} />}
              onClick={() => {
                setClosingCashInput(((closingDrawerCash || 0) / 100).toFixed(2));
                setIsDayCloseOpen(true);
              }}
            >
              Close Day
            </Button>
          ) : (
            <Badge tone="revenue" dot>
              Day Closed &amp; Verified
            </Badge>
          )}

          <Button id="btn-print-rojmel" variant="secondary" size="sm" icon={<Printer size={14} />} onClick={() => window.print()}>
            Print
          </Button>
        </div>
      </div>

      {isError && !rojmel ? (
        <ErrorState
          title={`Could not load Daily Rojmel for ${targetDate}`}
          message={(error as Error)?.message || 'Check your server connection and retry.'}
          onRetry={() => refetch()}
        />
      ) : isLoading && !rojmel ? (
        <RojmelSkeleton />
      ) : (
        <>
          <div className="print-only-header">
            <div className="print-header-top">
              <div>
                <h1 className="print-header-title">ગુજરાત સરકાર • પંચાયત, ગ્રામ ગૃહનિર્માણ અને ગ્રામ વિકાસ વિભાગ</h1>
                <div className="print-header-sub">e-Gram Vishwagram Project — VCE Digital Services Daily Cash Book (રોજમેળ)</div>
              </div>
              <div style={{ textAlign: 'right' }}>
                <div style={{ fontSize: '11pt', fontWeight: 800, color: '#111827' }} id="print-header-date">
                  Date: {targetDate}
                </div>
                <div style={{ fontSize: '8pt', color: '#4b5563' }}>Official Daybook Record</div>
              </div>
            </div>
            <div className="print-header-meta">
              <span>
                Gram Panchayat: {profile?.gram_panchayat || 'Pali'} | Taluka: {profile?.taluka || 'Pali'} | District: {profile?.district || 'Gandhinagar'}
              </span>
              <span>
                Center ID: {profile?.center_id || 'GJ-1234'} | VCE: {profile?.vce_name || 'VCE Operator'}
              </span>
            </div>
          </div>

          {isDeficit && (
            <div
              id="rojmel-deficit-banner"
              role="alert"
              style={{
                marginBottom: '20px',
                background: 'var(--expense-subtle)',
                border: '1px solid var(--expense-border)',
                color: 'var(--expense-text)',
                padding: '12px 16px',
                borderRadius: 'var(--radius-md)',
                display: 'flex',
                alignItems: 'center',
                gap: '12px',
              }}
            >
              <AlertCircle size={20} style={{ flexShrink: 0 }} />
              <div>
                <strong style={{ fontSize: 'var(--text-small)' }}>Cash Drawer Deficit Warning</strong>
                <span style={{ fontSize: 'var(--text-caption)', display: 'block', color: 'var(--text-secondary)' }}>
                  Calculated closing cash in drawer is negative ({formatINR(closingDrawerCash)}). Check unrecorded receipts or out-of-sequence payments.
                </span>
              </div>
            </div>
          )}

          {isDayClosed && (
            <div
              id="rojmel-lock-banner"
              role="status"
              style={{
                marginBottom: '20px',
                background: 'var(--revenue-subtle)',
                border: '1px solid var(--revenue-border)',
                color: 'var(--revenue-text)',
                padding: '12px 16px',
                borderRadius: 'var(--radius-md)',
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <CheckCircle2 size={18} />
                <span style={{ fontWeight: 600, fontSize: 'var(--text-small)' }}>Daybook Closed &amp; Verified</span>
              </div>
              <Badge tone="revenue" shape="tag">
                Reconciled
              </Badge>
            </div>
          )}

          <section className="metrics-grid" style={{ marginBottom: '20px' }}>
            <div className="stat-card">
              <div className="stat-card-header">
                <span className="stat-label">Opening Balances</span>
                <Badge tone="neutral" shape="tag">
                  Morning (શરૂઆત)
                </Badge>
              </div>
              <div style={{ marginTop: '6px' }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 'var(--text-small)', color: 'var(--text-muted)', marginBottom: '4px' }}>
                  <span>Cash Drawer:</span>
                  <strong className="font-tabular" style={{ color: 'var(--text-primary)' }}>
                    {formatINR(openingDrawerCash)}
                  </strong>
                </div>
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 'var(--text-small)', color: 'var(--text-muted)' }}>
                  <span>Bank / UPI:</span>
                  <strong className="font-tabular" style={{ color: 'var(--text-primary)' }}>
                    {formatINR(openingBankBalance)}
                  </strong>
                </div>
              </div>
            </div>

            <StatCard
              title="Total Inflows"
              value={totalAavak}
              valueId="val-today-aavak"
              pillLabel="+ Aavak (આવક)"
              tone="revenue"
              footer={
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 'var(--text-label)', color: 'var(--text-muted)', marginTop: '4px' }}>
                  <span>
                    Cash: <strong className="font-tabular" style={{ color: 'var(--text-primary)' }}>{formatINR(aavakCash)}</strong>
                  </span>
                  <span>
                    UPI: <strong className="font-tabular" style={{ color: 'var(--text-primary)' }}>{formatINR(aavakUpi)}</strong>
                  </span>
                </div>
              }
            />

            <StatCard
              title="Total Outflows"
              value={totalJavak}
              valueId="val-today-javak"
              pillLabel="- Javak (જાવક)"
              tone="expense"
              footer={
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 'var(--text-label)', color: 'var(--text-muted)', marginTop: '4px' }}>
                  <span>
                    Cash: <strong className="font-tabular" style={{ color: 'var(--text-primary)' }}>{formatINR(javakCash)}</strong>
                  </span>
                  <span>
                    UPI: <strong className="font-tabular" style={{ color: 'var(--text-primary)' }}>{formatINR(javakUpi)}</strong>
                  </span>
                </div>
              }
            />

            <StatCard
              title="Closing Drawer"
              value={closingDrawerCash}
              pillLabel="Akhar (આખર સિલક)"
              tone={isDeficit ? 'expense' : 'accent'}
              valueColor={isDeficit ? 'semantic' : 'default'}
              footer={
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 'var(--text-label)', color: 'var(--text-muted)', marginTop: '4px' }}>
                  <span>Cash on Hand</span>
                  <span>
                    Bank: <strong className="font-tabular" style={{ color: 'var(--text-primary)' }}>{formatINR(closingBankBalance)}</strong>
                  </span>
                </div>
              }
            />
          </section>

          <div className="show-on-mobile-only" style={{ marginBottom: '16px' }}>
            <Tabs
              ariaLabel="Rojmel daybook section"
              value={mobileTab}
              onChange={setMobileTab}
              options={[
                { value: 'aavak', label: 'Inflows (આવક)', icon: <ArrowDownLeft size={14} style={{ color: 'var(--revenue-text)' }} /> },
                { value: 'javak', label: 'Outflows (જાવક)', icon: <ArrowUpRight size={14} style={{ color: 'var(--expense-text)' }} /> },
              ]}
            />
          </div>

          <div className="rojmel-dual-grid" style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(340px, 1fr))', gap: '20px' }}>
            {/* Aavak / Inflow Card */}
            <div className={`card ${mobileTab !== 'aavak' ? 'hide-on-mobile' : ''}`} id="card-aavak">
              <div className="card-header">
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <span style={{ width: '8px', height: '8px', borderRadius: '2px', background: 'var(--revenue-solid)' }} />
                  <h2 className="card-title">Inflows / Receipts (આવક)</h2>
                </div>
                <Badge tone="revenue" shape="tag" className="font-tabular">
                  <span id="badge-total-aavak">{formatINR(totalAavak)}</span>
                </Badge>
              </div>

              <div className="table-container hide-on-mobile">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col">Time</th>
                      <th scope="col">Description / Citizen</th>
                      <th scope="col">Method</th>
                      <th scope="col" style={{ textAlign: 'right' }}>Amount (₹)</th>
                    </tr>
                  </thead>
                  <tbody id="tbody-aavak">
                    {aavakList.length === 0 ? (
                      <tr>
                        <td colSpan={4} style={{ padding: 0 }}>
                          <EmptyState title="No inflows recorded" description="Cash and UPI citizen receipts for this date appear here." />
                        </td>
                      </tr>
                    ) : (
                      aavakList.map((item: any, idx: number) => (
                        <tr key={idx}>
                          <td className="font-tabular" style={{ fontSize: 'var(--text-label)', color: 'var(--text-muted)', whiteSpace: 'nowrap' }}>
                            {formatEntryTime(item)}
                          </td>
                          <td>
                            <div style={{ fontWeight: 600, fontSize: 'var(--text-small)' }}>{item.title}</div>
                            {(item.category || item.person_name) && (
                              <div style={{ fontSize: 'var(--text-caption)', color: 'var(--text-muted)' }}>
                                {item.category || item.person_name}
                              </div>
                            )}
                          </td>
                          <td>
                            <Badge tone="neutral" shape="tag">
                              {item.method || item.payment_method || item.payment_mode || 'Cash'}
                            </Badge>
                          </td>
                          <td className="font-tabular" style={{ textAlign: 'right', fontWeight: 700, color: 'var(--revenue-text)' }}>
                            {formatINR(item.amount)}
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>

              <div className="mobile-card-list show-on-mobile-only" style={{ padding: '12px' }}>
                {aavakList.length === 0 ? (
                  <EmptyState title="No inflows recorded" description="No inflows for this date." />
                ) : (
                  aavakList.map((item: any, idx: number) => (
                    <div className="mobile-card" key={idx}>
                      <div className="mobile-card-header">
                        <div className="mobile-card-title-group">
                          <div className="mobile-card-title">{item.title}</div>
                          <div className="mobile-card-subtitle font-tabular">
                            {formatEntryTime(item)} • {item.method || item.payment_method || item.payment_mode || 'Cash'}
                          </div>
                        </div>
                        <span className="font-tabular" style={{ fontWeight: 700, color: 'var(--revenue-text)' }}>
                          +{formatINR(item.amount)}
                        </span>
                      </div>
                      {(item.category || item.person_name) && (
                        <div style={{ fontSize: 'var(--text-caption)', color: 'var(--text-muted)' }}>
                          {item.category || item.person_name}
                        </div>
                      )}
                    </div>
                  ))
                )}
              </div>
            </div>

            {/* Javak / Outflow Card */}
            <div className={`card ${mobileTab !== 'javak' ? 'hide-on-mobile' : ''}`} id="card-javak">
              <div className="card-header">
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <span style={{ width: '8px', height: '8px', borderRadius: '2px', background: 'var(--expense-solid)' }} />
                  <h2 className="card-title">Outflows / Payments (જાવક)</h2>
                </div>
                <Badge tone="expense" shape="tag" className="font-tabular">
                  <span id="badge-total-javak">{formatINR(totalJavak)}</span>
                </Badge>
              </div>

              <div className="table-container hide-on-mobile">
                <table className="data-table">
                  <thead>
                    <tr>
                      <th scope="col">Time</th>
                      <th scope="col">Expense / Category</th>
                      <th scope="col">Method</th>
                      <th scope="col" style={{ textAlign: 'right' }}>Amount (₹)</th>
                    </tr>
                  </thead>
                  <tbody id="tbody-javak">
                    {javakList.length === 0 ? (
                      <tr>
                        <td colSpan={4} style={{ padding: 0 }}>
                          <EmptyState title="No outflows recorded" description="Center expenses and remittances for this date appear here." />
                        </td>
                      </tr>
                    ) : (
                      javakList.map((item: any, idx: number) => (
                        <tr key={idx}>
                          <td className="font-tabular" style={{ fontSize: 'var(--text-label)', color: 'var(--text-muted)', whiteSpace: 'nowrap' }}>
                            {formatEntryTime(item)}
                          </td>
                          <td>
                            <div style={{ fontWeight: 600, fontSize: 'var(--text-small)' }}>{item.title}</div>
                            {item.category && <div style={{ fontSize: 'var(--text-caption)', color: 'var(--text-muted)' }}>{item.category}</div>}
                          </td>
                          <td>
                            <Badge tone="neutral" shape="tag">
                              {item.method || item.payment_method || item.payment_mode || 'Cash'}
                            </Badge>
                          </td>
                          <td className="font-tabular" style={{ textAlign: 'right', fontWeight: 700, color: 'var(--expense-text)' }}>
                            {formatINR(item.amount)}
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>

              <div className="mobile-card-list show-on-mobile-only" style={{ padding: '12px' }}>
                {javakList.length === 0 ? (
                  <EmptyState title="No outflows recorded" description="No outflows for this date." />
                ) : (
                  javakList.map((item: any, idx: number) => (
                    <div className="mobile-card" key={idx}>
                      <div className="mobile-card-header">
                        <div className="mobile-card-title-group">
                          <div className="mobile-card-title">{item.title}</div>
                          <div className="mobile-card-subtitle font-tabular">
                            {formatEntryTime(item)} • {item.method || item.payment_method || item.payment_mode || 'Cash'}
                          </div>
                        </div>
                        <span className="font-tabular" style={{ fontWeight: 700, color: 'var(--expense-text)' }}>
                          -{formatINR(item.amount)}
                        </span>
                      </div>
                      {item.category && (
                        <div style={{ fontSize: 'var(--text-caption)', color: 'var(--text-muted)' }}>{item.category}</div>
                      )}
                    </div>
                  ))
                )}
              </div>
            </div>
          </div>
        </>
      )}

      <Modal
        isOpen={isRemitOpen}
        onClose={() => setIsRemitOpen(false)}
        title="Gram Panchayat Revenue Remittance"
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setIsRemitOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" form="remit-gp-form" variant="primary" loading={createRemitMutation.isPending}>
              Confirm Remittance
            </Button>
          </>
        }
      >
        <form
          id="remit-gp-form"
          onSubmit={(e) => {
            e.preventDefault();
            createRemitMutation.mutate();
          }}
        >
          <div className="form-group">
            <label className="form-label" htmlFor="remit-amount">
              Remittance Amount (₹) *
            </label>
            <input
              id="remit-amount"
              type="number"
              className="form-control font-tabular"
              placeholder="e.g. 500"
              value={remitAmount}
              onChange={(e) => setRemitAmount(e.target.value)}
              required
              min="1"
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="remit-mode">
              Payment Mode
            </label>
            <select id="remit-mode" className="form-select" value={remitMode} onChange={(e) => setRemitMode(e.target.value)}>
              <option value="UPI">UPI (QR Code / VPA)</option>
              <option value="Cash">Cash to Talati</option>
              <option value="Bank Transfer">Direct Bank Transfer</option>
            </select>
          </div>
          <div className="form-group" style={{ marginBottom: 0 }}>
            <label className="form-label" htmlFor="remit-ref">
              Challan / Bank Ref No. (Optional)
            </label>
            <input
              id="remit-ref"
              type="text"
              className="form-control font-mono"
              placeholder="e.g. UTR-9982441"
              value={remitRef}
              onChange={(e) => setRemitRef(e.target.value)}
            />
          </div>
        </form>
      </Modal>

      <Modal
        isOpen={isDayCloseOpen}
        onClose={() => setIsDayCloseOpen(false)}
        title="Close Daybook & Reconcile Cash"
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setIsDayCloseOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" form="day-close-form" variant="primary" loading={closeDayMutation.isPending}>
              Close &amp; Lock Daybook
            </Button>
          </>
        }
      >
        <form
          id="day-close-form"
          onSubmit={(e) => {
            e.preventDefault();
            closeDayMutation.mutate();
          }}
        >
          <div className="form-group">
            <label className="form-label" htmlFor="close-cash-input">
              Physical Cash Count in Drawer (₹) *
            </label>
            <input
              id="close-cash-input"
              type="number"
              step="0.01"
              className="form-control font-tabular"
              placeholder="Physical cash counted"
              value={closingCashInput}
              onChange={(e) => setClosingCashInput(e.target.value)}
              required
            />
            <small className="font-tabular" style={{ color: 'var(--text-muted)', display: 'block', marginTop: '4px' }}>
              System expected drawer cash: {formatINR(closingDrawerCash)}
            </small>
          </div>

          <div className="form-group" style={{ marginBottom: 0 }}>
            <label className="form-label" htmlFor="close-notes-input">
              Day Closing Notes
            </label>
            <textarea
              id="close-notes-input"
              className="form-control"
              rows={2}
              placeholder="Any notes or variance explanations..."
              value={closeNotes}
              onChange={(e) => setCloseNotes(e.target.value)}
            />
          </div>
        </form>
      </Modal>
    </>
  );
};
export default DailyRojmelPage;
