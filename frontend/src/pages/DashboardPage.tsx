import React, { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { Plus, Printer, BookOpen, Wallet, AlertTriangle } from 'lucide-react';
import { dashboardApi, vceApi, formatINR, rupeesToPaise } from '../api/client';
import { useToast } from '../context/ToastContext';
import { QuickEntryModal } from '../components/common/QuickEntryModal';
import { DashboardSkeleton } from '../components/common/PageSkeletons';
import { StatCard } from '../components/common/StatCard';
import { Badge } from '../components/common/Badge';
import { Button } from '../components/common/Button';
import { Modal } from '../components/common/Modal';
import { EmptyState } from '../components/common/EmptyState';
import { ErrorState } from '../components/common/ErrorState';

export const DashboardPage: React.FC = () => {
  const [preset, setPreset] = useState<string>('this_month');
  const [customStart, setCustomStart] = useState<string>('');
  const [customEnd, setCustomEnd] = useState<string>('');
  const [quickEntryOpen, setQuickEntryOpen] = useState(false);
  const [quickEntryPrefill, setQuickEntryPrefill] = useState<string | undefined>(undefined);

  const [walletModalOpen, setWalletModalOpen] = useState(false);
  const [selectedWallet, setSelectedWallet] = useState<{ id: number; name: string } | null>(null);
  const [topupAmount, setTopupAmount] = useState('');
  const [topupMethod, setTopupMethod] = useState('UPI');
  const [topupRef, setTopupRef] = useState('');

  const toast = useToast();
  const queryClient = useQueryClient();

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['dashboard', preset, customStart, customEnd],
    queryFn: () => dashboardApi.get(preset, customStart || undefined, customEnd || undefined),
    placeholderData: (previousData) => previousData,
    refetchInterval: 30000,
  });

  const { data: walletsData } = useQuery({
    queryKey: ['wallets'],
    queryFn: () => vceApi.getWallets(),
  });

  const topupMutation = useMutation({
    mutationFn: async () => {
      if (!selectedWallet) throw new Error('No wallet selected.');
      if (!topupAmount) throw new Error('Please enter top-up amount.');
      return vceApi.topupWallet(selectedWallet.id, {
        amount: rupeesToPaise(topupAmount),
        payment_method: topupMethod,
        reference_no: topupRef,
      });
    },
    onSuccess: () => {
      toast.success('Wallet topped up successfully.');
      queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      queryClient.invalidateQueries({ queryKey: ['wallets'] });
      setWalletModalOpen(false);
      setTopupAmount('');
      setTopupRef('');
    },
    onError: (err: any) => toast.error(err.message || 'Failed to top-up wallet'),
  });

  const m = data?.metrics || {
    today_revenue: 0,
    today_expenses: 0,
    today_profit: 0,
    today_citizen_cash: 0,
    today_citizen_upi: 0,
    total_pending_udhar: 0,
    active_applications_count: 0,
    period_revenue: 0,
    period_expenses: 0,
    period_profit: 0,
    net_commission_revenue: 0,
    panchayat_share_payable: 0,
    total_panchayat_remitted: 0,
    portal_wallets_balance: 0,
    pending_dept_claims: 0,
  };

  const rawTrend = data?.revenue_vs_expenses_trend;
  const trendPoints: { date: string; revenue: number; expenses: number }[] = Array.isArray(rawTrend)
    ? rawTrend
    : (rawTrend?.labels || []).map((label: string, i: number) => ({
        date: label,
        revenue: rawTrend?.revenue?.[i] || 0,
        expenses: rawTrend?.expenses?.[i] || 0,
      }));

  const expenseCategories = data?.expenses_by_category || [];
  const todaysWork = data?.todays_work || [];
  const walletList = walletsData || data?.portal_wallets || [];
  const lowWallets = walletList.filter((w) => {
    const bal = w.current_balance ?? w.balance ?? 0;
    const min = w.min_alert_balance ?? w.low_balance_threshold ?? 0;
    return Boolean(w.is_low_balance) || (min > 0 && bal <= min);
  });

  let maxTrendVal = 5000;
  trendPoints.forEach((p) => {
    if (p.revenue > maxTrendVal) maxTrendVal = p.revenue;
    if (p.expenses > maxTrendVal) maxTrendVal = p.expenses;
  });

  const openRecharge = (wallet?: { id: number; portal_name: string }) => {
    if (wallet) {
      setSelectedWallet({ id: Number(wallet.id), name: wallet.portal_name });
      setWalletModalOpen(true);
      return;
    }
    if (walletList.length > 0) {
      setSelectedWallet({ id: Number(walletList[0].id), name: walletList[0].portal_name });
      setWalletModalOpen(true);
    } else {
      toast.info('No portal wallets found. Configure wallets in Settings.');
    }
  };

  const getStatusTone = (status: string): 'revenue' | 'expense' | 'warning' | 'info' | 'neutral' => {
    if (!status) return 'neutral';
    if (status === 'Completed / Delivered' || status === 'Completed') return 'revenue';
    if (status === 'Ready / Printed') return 'info';
    if (status === 'In Progress') return 'warning';
    if (status.includes('Cancelled') || status.includes('Rejected')) return 'expense';
    return 'neutral';
  };

  return (
    <>
      <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: '12px', marginBottom: '20px' }}>
        <div className="dash-action-toolbar" style={{ margin: 0 }}>
          <Button
            id="btn-quick-new-app"
            variant="primary"
            icon={<Plus size={15} strokeWidth={2.25} />}
            onClick={() => {
              setQuickEntryPrefill(undefined);
              setQuickEntryOpen(true);
            }}
          >
            New Token (નવી અરજી)
          </Button>
          <Button
            id="btn-quick-712"
            variant="secondary"
            icon={<Printer size={15} strokeWidth={1.75} />}
            onClick={() => {
              setQuickEntryPrefill('AnyRoR 7/12 & 8-A Print');
              setQuickEntryOpen(true);
            }}
          >
            7/12 &amp; 8-A Print
          </Button>
          <Link to="/rojmel" className="btn btn-secondary">
            <BookOpen size={15} strokeWidth={1.75} />
            <span>Daily Rojmel (રોજમેળ)</span>
          </Link>
          <Button
            id="btn-quick-recharge"
            variant="secondary"
            icon={<Wallet size={15} strokeWidth={1.75} />}
            onClick={() => openRecharge()}
          >
            Portal Wallet Top-up
          </Button>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
          <select
            id="dash-preset-select"
            aria-label="Dashboard date preset"
            className="form-select"
            value={preset}
            onChange={(e) => setPreset(e.target.value)}
            style={{ width: 'auto', fontSize: 'var(--text-small)', fontWeight: 500 }}
          >
            <option value="this_month">This Month</option>
            <option value="this_fy">This Financial Year (FY 2026-27)</option>
            <option value="today">Today</option>
            <option value="yesterday">Yesterday</option>
            <option value="this_week">This Week</option>
            <option value="last_fy">Previous FY</option>
            <option value="this_year">This Calendar Year</option>
            <option value="all">All Time</option>
            <option value="custom">Custom Range</option>
          </select>
          {preset === 'custom' && (
            <div id="custom-range-inputs" style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
              <input
                type="date"
                id="dash-date-start"
                aria-label="Start date"
                className="form-control font-tabular"
                value={customStart}
                onChange={(e) => setCustomStart(e.target.value)}
                style={{ width: '140px' }}
              />
              <span style={{ color: 'var(--text-subtle)' }}>–</span>
              <input
                type="date"
                id="dash-date-end"
                aria-label="End date"
                className="form-control font-tabular"
                value={customEnd}
                onChange={(e) => setCustomEnd(e.target.value)}
                style={{ width: '140px' }}
              />
            </div>
          )}
        </div>
      </div>

      {lowWallets.length > 0 && (
        <div
          role="status"
          style={{
            marginBottom: '16px',
            padding: '10px 14px',
            backgroundColor: 'var(--warning-subtle)',
            border: '1px solid var(--warning-border)',
            borderRadius: 'var(--radius-md)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            flexWrap: 'wrap',
            gap: '8px',
          }}
        >
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', fontSize: 'var(--text-small)', color: 'var(--warning-text)', fontWeight: 600 }}>
            <AlertTriangle size={16} />
            <span>
              Low Portal Wallet Float: {lowWallets[0].portal_name} ({formatINR(lowWallets[0].current_balance ?? lowWallets[0].balance ?? 0)})
            </span>
          </div>
          <Button size="sm" variant="secondary" onClick={() => openRecharge(lowWallets[0])}>
            Top-up Now
          </Button>
        </div>
      )}

      {isError && !data ? (
        <ErrorState
          title="Could not load dashboard metrics"
          message={(error as Error)?.message || 'Check your connection and retry.'}
          onRetry={() => refetch()}
        />
      ) : isLoading && !data ? (
        <DashboardSkeleton />
      ) : (
        <>
          <section className="metrics-grid">
            <StatCard
              title="Today's Revenue"
              value={m.today_revenue}
              valueId="val-today-revenue"
              pillLabel="+ Inflows (આવક)"
              tone="revenue"
              footer={
                <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 'var(--text-label)', color: 'var(--text-muted)', marginTop: '4px' }}>
                  <span>
                    Cash: <strong id="sub-dash-cash" className="font-tabular" style={{ color: 'var(--text-primary)' }}>{formatINR(m.today_citizen_cash)}</strong>
                  </span>
                  <span>
                    UPI: <strong id="sub-dash-upi" className="font-tabular" style={{ color: 'var(--text-primary)' }}>{formatINR(m.today_citizen_upi)}</strong>
                  </span>
                </div>
              }
            />

            <StatCard
              title="Today's Expenses"
              value={m.today_expenses}
              valueId="val-today-expenses"
              pillLabel="- Outflows (જાવક)"
              tone="expense"
              subtext="Paper, toner, broadband & utilities"
            />

            <StatCard
              title="Today's Net Profit"
              value={m.today_profit}
              valueId="val-today-profit"
              pillLabel="Net Balance (શુદ્ધ)"
              tone="accent"
              subtext="Revenue − Center Expenses = Net"
            />

            <StatCard
              title="Citizen Udhar Balance"
              value={m.total_pending_udhar}
              valueId="val-pending-udhar"
              pillLabel="Khata (બાકી ઉધાર)"
              tone="pending"
              subtext="Total outstanding village credit"
            />
          </section>

          <section className="card" style={{ marginBottom: '20px' }}>
            <div
              className="card-body period-totals-row"
              style={{
                display: 'flex',
                flexWrap: 'wrap',
                justifyContent: 'space-around',
                gap: '16px',
                textAlign: 'center',
              }}
            >
              <div>
                <div className="stat-label">Gross Citizen Collections</div>
                <div className="stat-value font-tabular" style={{ fontSize: '1.35rem', marginTop: '4px' }} id="val-period-revenue">
                  {formatINR(m.period_revenue)}
                </div>
                <div style={{ fontSize: 'var(--text-label)', color: 'var(--text-muted)', marginTop: '2px' }}>Total cash &amp; UPI receipts</div>
              </div>
              <div style={{ borderLeft: '1px solid var(--border-subtle)', paddingLeft: '24px' }}>
                <div className="stat-label">Net Commission (Sec 44ADA)</div>
                <div className="stat-value font-tabular" style={{ fontSize: '1.35rem', marginTop: '4px', color: 'var(--revenue-text)' }} id="val-period-commission">
                  {formatINR(m.net_commission_revenue)}
                </div>
                <div style={{ fontSize: 'var(--text-label)', color: 'var(--text-muted)', marginTop: '2px' }}>True VCE taxable turnover</div>
              </div>
              <div style={{ borderLeft: '1px solid var(--border-subtle)', paddingLeft: '24px' }}>
                <div className="stat-label">Period Expenses</div>
                <div className="stat-value font-tabular" style={{ fontSize: '1.35rem', marginTop: '4px' }} id="val-period-expenses">
                  {formatINR(m.period_expenses)}
                </div>
                <div style={{ fontSize: 'var(--text-label)', color: 'var(--text-muted)', marginTop: '2px' }}>Paper, toner, broadband</div>
              </div>
              <div style={{ borderLeft: '1px solid var(--border-subtle)', paddingLeft: '24px' }}>
                <div className="stat-label">Net Cash Profit</div>
                <div className="stat-value font-tabular" style={{ fontSize: '1.35rem', marginTop: '4px' }} id="val-period-profit">
                  {formatINR(m.period_profit)}
                </div>
                <div style={{ fontSize: 'var(--text-label)', color: 'var(--text-muted)', marginTop: '2px' }}>Operating surplus</div>
              </div>
              <div style={{ borderLeft: '1px solid var(--border-subtle)', paddingLeft: '24px' }}>
                <div className="stat-label">Panchayat Share Payable</div>
                <div className="stat-value font-tabular" style={{ fontSize: '1.35rem', marginTop: '4px', color: 'var(--accent-text)' }} id="val-panchayat-share">
                  {formatINR(m.panchayat_share_payable)}
                </div>
                <div style={{ fontSize: 'var(--text-label)', color: 'var(--text-muted)', marginTop: '2px' }} id="sub-panchayat-remitted">
                  Remitted: {formatINR(m.total_panchayat_remitted)}
                </div>
              </div>
            </div>
          </section>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(320px, 1fr))', gap: '20px', marginBottom: '20px' }}>
            <div className="card">
              <div className="card-header">
                <h2 className="card-title">Daily Cash Movement (Last 7 Days)</h2>
                <div style={{ display: 'flex', gap: '12px', fontSize: 'var(--text-label)', color: 'var(--text-muted)', fontWeight: 500 }}>
                  <span style={{ display: 'flex', alignItems: 'center', gap: '5px' }}>
                    <span style={{ width: '8px', height: '8px', background: 'var(--revenue-solid)', borderRadius: '2px' }} /> Inflows (આવક)
                  </span>
                  <span style={{ display: 'flex', alignItems: 'center', gap: '5px' }}>
                    <span style={{ width: '8px', height: '8px', background: 'var(--expense-solid)', borderRadius: '2px' }} /> Outflows (જાવક)
                  </span>
                </div>
              </div>
              <div className="card-body">
                {trendPoints.length === 0 ? (
                  <EmptyState title="No trend data" description="Cash inflows and outflows over the last 7 days will appear here." />
                ) : (
                  <>
                    <div
                      style={{
                        display: 'flex',
                        alignItems: 'flex-end',
                        justifyContent: 'space-between',
                        height: '180px',
                        gap: '10px',
                        borderBottom: '1px solid var(--border-default)',
                        paddingBottom: '4px',
                      }}
                      id="trend-bar-chart"
                    >
                      {trendPoints.map((p, idx) => {
                        const revH = p.revenue > 0 ? Math.max(6, Math.round((p.revenue / maxTrendVal) * 150)) : 2;
                        const expH = p.expenses > 0 ? Math.max(6, Math.round((p.expenses / maxTrendVal) * 150)) : 2;
                        const d = new Date(p.date);
                        const dateLabel = !isNaN(d.getTime())
                          ? d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
                          : p.date.slice(5);

                        return (
                          <div
                            key={idx}
                            aria-label={`${dateLabel}: Inflow ${formatINR(p.revenue)}, Outflow ${formatINR(p.expenses)}`}
                            title={`${dateLabel}\nInflow: ${formatINR(p.revenue)}\nOutflow: ${formatINR(p.expenses)}`}
                            style={{ flex: 1, display: 'flex', flexDirection: 'column', alignItems: 'center', height: '100%', justifyContent: 'flex-end' }}
                          >
                            <div style={{ display: 'flex', gap: '4px', alignItems: 'flex-end', height: '160px', width: '100%', justifyContent: 'center' }}>
                              <div
                                className="trend-bar-animated"
                                style={{
                                  width: '14px',
                                  maxWidth: '42%',
                                  height: `${revH}px`,
                                  background: 'var(--revenue-solid)',
                                  borderRadius: '3px 3px 0 0',
                                  animationDelay: `${idx * 20}ms`,
                                }}
                              />
                              <div
                                className="trend-bar-animated"
                                style={{
                                  width: '14px',
                                  maxWidth: '42%',
                                  height: `${expH}px`,
                                  background: 'var(--expense-solid)',
                                  borderRadius: '3px 3px 0 0',
                                  animationDelay: `${idx * 20}ms`,
                                }}
                              />
                            </div>
                          </div>
                        );
                      })}
                    </div>
                    <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: '8px' }} id="trend-bar-dates">
                      {trendPoints.map((p, idx) => {
                        const d = new Date(p.date);
                        const dateLabel = !isNaN(d.getTime())
                          ? d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
                          : p.date.slice(5);
                        return (
                          <div key={idx} className="font-tabular" style={{ flex: 1, textAlign: 'center', fontSize: 'var(--text-caption)', color: 'var(--text-muted)', fontWeight: 500 }}>
                            {dateLabel}
                          </div>
                        );
                      })}
                    </div>
                  </>
                )}
              </div>
            </div>

            <div className="card">
              <div className="card-header">
                <h2 className="card-title">Center Expenses Breakdown</h2>
              </div>
              <div className="card-body" id="expense-breakdown-list">
                {expenseCategories.length === 0 ? (
                  <EmptyState title="No expenses recorded" description="Operating costs like paper, toner, and internet will break down here." />
                ) : (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '12px' }}>
                    {expenseCategories.map((cat: any, idx: number) => (
                      <div key={idx}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 'var(--text-small)', marginBottom: '6px' }}>
                          <span style={{ color: 'var(--text-secondary)' }}>{cat.label}</span>
                          <span className="font-tabular" style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
                            {formatINR(cat.amount)}{' '}
                            <span style={{ color: 'var(--text-muted)', fontWeight: 400 }}>({cat.percentage}%)</span>
                          </span>
                        </div>
                        <div style={{ width: '100%', height: '6px', background: 'var(--bg-elevated)', border: '1px solid var(--border-subtle)', borderRadius: 'var(--radius-xs)', overflow: 'hidden' }}>
                          <div
                            className="progress-bar-animated"
                            style={{
                              width: '100%',
                              height: '100%',
                              background: 'var(--expense-solid)',
                              transform: `scaleX(${Math.max(0, Math.min(100, cat.percentage)) / 100})`,
                            }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          </div>

          <div className="card">
            <div className="card-header">
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <h2 className="card-title">Today's Citizen Applications</h2>
                <Badge tone="neutral" shape="tag" className="font-tabular">
                  {todaysWork.length} records
                </Badge>
              </div>
              <Link to="/work" className="btn btn-secondary btn-sm">
                View All Applications
              </Link>
            </div>

            <div className="table-container hide-on-mobile">
              <table className="data-table">
                <thead>
                  <tr>
                    <th scope="col" style={{ width: '140px' }}>Token No.</th>
                    <th scope="col">Citizen Name</th>
                    <th scope="col">Service Details</th>
                    <th scope="col" style={{ width: '130px' }}>Portal</th>
                    <th scope="col" style={{ width: '140px' }}>Status</th>
                    <th scope="col" style={{ width: '100px', textAlign: 'right' }}>Total Fee</th>
                    <th scope="col" style={{ width: '110px', textAlign: 'right' }}>Pending</th>
                  </tr>
                </thead>
                <tbody id="tbody-today-work">
                  {todaysWork.length === 0 ? (
                    <tr>
                      <td colSpan={7} style={{ padding: 0 }}>
                        <EmptyState
                          title="No applications recorded today"
                          description="Create a new service token to track fees and portal deductions."
                          actionText="New Token"
                          onAction={() => {
                            setQuickEntryPrefill(undefined);
                            setQuickEntryOpen(true);
                          }}
                        />
                      </td>
                    </tr>
                  ) : (
                    todaysWork.map((w: any) => {
                      const token = w.token_no || `TK-${w.id}`;
                      const pending = Math.max(0, (w.agreed_amount || 0) - (w.received_amount || 0));

                      return (
                        <tr key={w.id}>
                          <td style={{ whiteSpace: 'nowrap' }}>
                            <span className="token-pill">{token}</span>
                          </td>
                          <td className="font-gujarati" style={{ fontWeight: 600 }}>
                            {w.person_name || 'Citizen'}
                          </td>
                          <td>
                            <div style={{ fontWeight: 600, fontSize: 'var(--text-small)' }}>{w.title}</div>
                            <div style={{ fontSize: 'var(--text-label)', color: 'var(--text-muted)' }}>
                              {w.service_category || w.category || ''}
                            </div>
                          </td>
                          <td>
                            <Badge tone="warning" shape="tag">
                              {w.portal_name || 'General'}
                            </Badge>
                          </td>
                          <td style={{ whiteSpace: 'nowrap' }}>
                            <Badge tone={getStatusTone(w.status)} dot>
                              {w.status}
                            </Badge>
                          </td>
                          <td className="font-tabular" style={{ textAlign: 'right', fontWeight: 600 }}>
                            {formatINR(w.agreed_amount)}
                          </td>
                          <td
                            className="font-tabular"
                            style={{
                              textAlign: 'right',
                              fontWeight: 700,
                              color: pending > 0 ? 'var(--expense-text)' : 'var(--revenue-text)',
                            }}
                          >
                            {formatINR(pending)}
                          </td>
                        </tr>
                      );
                    })
                  )}
                </tbody>
              </table>
            </div>

            <div className="mobile-card-list show-on-mobile-only" id="mobile-today-work-list" style={{ padding: '12px' }}>
              {todaysWork.length === 0 ? (
                <EmptyState
                  title="No applications today"
                  description="Tap New Token above to record your first service."
                />
              ) : (
                todaysWork.map((w: any) => {
                  const token = w.token_no || `TK-${w.id}`;
                  const fee = w.agreed_amount || 0;
                  const received = w.received_amount || 0;
                  const pending = Math.max(0, fee - received);

                  return (
                    <div className="mobile-card" key={w.id}>
                      <div className="mobile-card-header">
                        <div className="mobile-card-title-group">
                          <span className="font-mono" style={{ fontWeight: 600, color: 'var(--accent-text)', fontSize: 'var(--text-label)' }}>
                            {token}
                          </span>
                          <div className="mobile-card-title">{w.person_name || 'Walk-in Citizen'}</div>
                        </div>
                        <Badge tone={getStatusTone(w.status)} dot>
                          {w.status}
                        </Badge>
                      </div>
                      <div className="mobile-card-body">
                        <div style={{ fontWeight: 600, color: 'var(--text-primary)' }}>{w.title}</div>
                        <div className="mobile-card-subtitle">
                          <span>{w.service_category || w.category || 'General'}</span>
                          {w.portal_name && (
                            <>
                              <span>•</span>
                              <span style={{ color: 'var(--warning-text)', fontWeight: 600 }}>{w.portal_name}</span>
                            </>
                          )}
                        </div>
                        <div className="mobile-card-metric-row">
                          <div>
                            <div className="mobile-card-metric-label">Total Fee</div>
                            <div className="mobile-card-metric-val font-tabular">{formatINR(fee)}</div>
                          </div>
                          <div>
                            <div className="mobile-card-metric-label">Received</div>
                            <div className="mobile-card-metric-val font-tabular" style={{ color: 'var(--revenue-text)' }}>
                              {formatINR(received)}
                            </div>
                          </div>
                          <div>
                            <div className="mobile-card-metric-label">Pending</div>
                            <div className="mobile-card-metric-val font-tabular" style={{ color: pending > 0 ? 'var(--expense-text)' : 'var(--revenue-text)' }}>
                              {formatINR(pending)}
                            </div>
                          </div>
                        </div>
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          </div>
        </>
      )}

      <Modal
        isOpen={walletModalOpen}
        onClose={() => setWalletModalOpen(false)}
        title="Wallet Recharge / Top-up"
        subtitle={selectedWallet?.name}
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setWalletModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" form="wallet-topup-form" variant="primary" loading={topupMutation.isPending}>
              Confirm Top-up
            </Button>
          </>
        }
      >
        <form
          id="wallet-topup-form"
          onSubmit={(e) => {
            e.preventDefault();
            topupMutation.mutate();
          }}
        >
          {walletList.length > 1 && (
            <div className="form-group">
              <label className="form-label" htmlFor="input-topup-wallet">
                Portal Wallet
              </label>
              <select
                id="input-topup-wallet"
                className="form-select"
                value={selectedWallet?.id || ''}
                onChange={(e) => {
                  const found = walletList.find((w) => Number(w.id) === Number(e.target.value));
                  if (found) setSelectedWallet({ id: Number(found.id), name: found.portal_name });
                }}
              >
                {walletList.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.portal_name} ({formatINR(w.current_balance ?? w.balance ?? 0)})
                  </option>
                ))}
              </select>
            </div>
          )}

          <div className="form-group">
            <label className="form-label" htmlFor="input-topup-amt">
              Top-up Amount (₹) *
            </label>
            <input
              type="number"
              id="input-topup-amt"
              className="form-control font-tabular"
              min="1"
              step="1"
              placeholder="e.g. 500"
              value={topupAmount}
              onChange={(e) => setTopupAmount(e.target.value)}
              required
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="input-topup-method">
              Payment Method
            </label>
            <select
              id="input-topup-method"
              className="form-select"
              value={topupMethod}
              onChange={(e) => setTopupMethod(e.target.value)}
            >
              <option value="UPI">UPI / PhonePe / GPay</option>
              <option value="Bank Transfer">Net Banking (IMPS/NEFT)</option>
              <option value="Debit Card">Debit Card</option>
            </select>
          </div>
          <div className="form-group" style={{ marginBottom: 0 }}>
            <label className="form-label" htmlFor="input-topup-ref">
              Bank Reference / UTR No.
            </label>
            <input
              type="text"
              id="input-topup-ref"
              className="form-control font-mono"
              placeholder="UPI Reference No."
              value={topupRef}
              onChange={(e) => setTopupRef(e.target.value)}
            />
          </div>
        </form>
      </Modal>

      <QuickEntryModal
        isOpen={quickEntryOpen}
        onClose={() => setQuickEntryOpen(false)}
        initialService={quickEntryPrefill}
      />
    </>
  );
};
export default DashboardPage;
