import React from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  CreditCard,
  FileText,
  Landmark,
  ShieldAlert,
  UserCheck,
  UserPlus,
  Wallet,
} from 'lucide-react';
import {
  AIProposedAction,
  Citizen,
  PortalWallet,
} from '../../types';
import { formatINR, paiseToRupees, rupeesToPaise } from '../../api/client';
import { Badge } from '../common/Badge';

interface EditableActionCardProps {
  action: AIProposedAction;
  index: number;
  citizens: Citizen[];
  wallets: PortalWallet[];
  onChange: (updated: AIProposedAction) => void;
}

const PAYMENT_MODES = ['Cash', 'UPI', 'Online', 'Bank Transfer', 'Cheque', 'Udhar'];

export const EditableActionCard: React.FC<EditableActionCardProps> = ({
  action,
  index,
  citizens,
  wallets,
  onChange,
}) => {
  const update = (patch: Partial<AIProposedAction>) => {
    onChange({ ...action, ...patch });
  };

  const hasErrors = action.warnings.some((w) => w.severity === 'error');
  const confidencePct = Math.round((action.confidence || 0) * 100);

  const renderCitizenSection = () => {
    if (!action.citizen_match) return null;
    const cm = action.citizen_match;
    const matchedCitizen =
      cm.existing_citizen ||
      (cm.person_id ? citizens.find((c) => c.id === cm.person_id) : undefined);

    return (
      <div
        style={{
          padding: '10px 12px',
          borderRadius: 'var(--radius-sm)',
          background: 'var(--bg-elevated)',
          border: '1px solid var(--border-subtle)',
          display: 'flex',
          flexDirection: 'column',
          gap: '8px',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px' }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
            {cm.match_type === 'existing' && matchedCitizen ? (
              <Badge tone="revenue" dot>
                <UserCheck size={12} />
                Existing #{matchedCitizen.id}: {matchedCitizen.name} (Udhar{' '}
                {formatINR(matchedCitizen.total_pending || 0)})
              </Badge>
            ) : cm.match_type === 'new' ? (
              <Badge tone="info" dot>
                <UserPlus size={12} />
                New Citizen: {cm.proposed_citizen?.name || 'Unnamed'}
              </Badge>
            ) : (
              <Badge tone="neutral">Walk-in Citizen</Badge>
            )}
          </div>

          <select
            aria-label="Citizen resolution mode"
            className="form-control"
            style={{ width: 'auto', minHeight: '30px', padding: '2px 8px', fontSize: 'var(--text-caption)' }}
            value={cm.match_type}
            onChange={(e) => {
              const nextType = e.target.value as 'existing' | 'new' | 'walk_in';
              if (nextType === 'existing') {
                const fallback = cm.candidates[0] || citizens[0];
                update({
                  citizen_match: {
                    ...cm,
                    match_type: 'existing',
                    person_id: fallback?.id ?? null,
                    existing_citizen: fallback
                      ? {
                          id: fallback.id,
                          name: fallback.name,
                          phone: fallback.phone,
                          village: fallback.village || '',
                          khata_no: fallback.khata_no || '',
                          ration_card_no: fallback.ration_card_no || '',
                          total_pending: fallback.total_pending || 0,
                          score: 1,
                        }
                      : null,
                  },
                });
              } else if (nextType === 'new') {
                update({
                  citizen_match: {
                    ...cm,
                    match_type: 'new',
                    person_id: null,
                    proposed_citizen: cm.proposed_citizen || {
                      name: matchedCitizen?.name || '',
                      village: 'Pali',
                      phone: '',
                      khata_no: '',
                    },
                  },
                });
              } else {
                update({
                  citizen_match: {
                    ...cm,
                    match_type: 'walk_in',
                    person_id: null,
                  },
                });
              }
            }}
          >
            <option value="existing">Match Existing Citizen</option>
            <option value="new">Create New Citizen</option>
            <option value="walk_in">Walk-in Citizen</option>
          </select>
        </div>

        {cm.match_type === 'existing' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
            <label className="form-label" style={{ marginBottom: 0, fontSize: 'var(--text-caption)' }}>
              Select Citizen Record
            </label>
            <select
              className="form-control"
              style={{ minHeight: '34px', fontSize: 'var(--text-small)' }}
              value={cm.person_id ?? ''}
              onChange={(e) => {
                const pid = Number(e.target.value);
                const found = citizens.find((c) => c.id === pid);
                update({
                  citizen_match: {
                    ...cm,
                    match_type: 'existing',
                    person_id: pid || null,
                    existing_citizen: found
                      ? {
                          id: found.id,
                          name: found.name,
                          phone: found.phone,
                          village: found.village || '',
                          khata_no: found.khata_no || '',
                          ration_card_no: found.ration_card_no || '',
                          total_pending: found.total_pending || 0,
                          score: 1,
                        }
                      : null,
                  },
                });
              }}
            >
              <option value="">-- Choose Citizen --</option>
              {citizens.map((c) => (
                <option key={c.id} value={c.id}>
                  #{c.id} {c.name} {c.village ? `(${c.village})` : ''} — Udhar {formatINR(c.total_pending || 0)}
                </option>
              ))}
            </select>
          </div>
        )}

        {cm.match_type === 'new' && cm.proposed_citizen && (
          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))', gap: '8px' }}>
            <div>
              <label className="form-label" style={{ fontSize: 'var(--text-caption)', marginBottom: '2px' }}>
                Citizen Name *
              </label>
              <input
                type="text"
                className="form-control"
                style={{ minHeight: '32px', fontSize: 'var(--text-small)' }}
                value={cm.proposed_citizen.name}
                onChange={(e) =>
                  update({
                    citizen_match: {
                      ...cm,
                      proposed_citizen: { ...cm.proposed_citizen!, name: e.target.value },
                    },
                  })
                }
              />
            </div>
            <div>
              <label className="form-label" style={{ fontSize: 'var(--text-caption)', marginBottom: '2px' }}>
                Village
              </label>
              <input
                type="text"
                className="form-control"
                style={{ minHeight: '32px', fontSize: 'var(--text-small)' }}
                value={cm.proposed_citizen.village || ''}
                onChange={(e) =>
                  update({
                    citizen_match: {
                      ...cm,
                      proposed_citizen: { ...cm.proposed_citizen!, village: e.target.value },
                    },
                  })
                }
              />
            </div>
            <div>
              <label className="form-label" style={{ fontSize: 'var(--text-caption)', marginBottom: '2px' }}>
                Phone
              </label>
              <input
                type="text"
                className="form-control"
                style={{ minHeight: '32px', fontSize: 'var(--text-small)' }}
                value={cm.proposed_citizen.phone || ''}
                onChange={(e) =>
                  update({
                    citizen_match: {
                      ...cm,
                      proposed_citizen: { ...cm.proposed_citizen!, phone: e.target.value },
                    },
                  })
                }
              />
            </div>
            <div>
              <label className="form-label" style={{ fontSize: 'var(--text-caption)', marginBottom: '2px' }}>
                Aadhaar Last 4
              </label>
              <input
                type="text"
                maxLength={4}
                placeholder="1234"
                className="form-control font-tabular"
                style={{ minHeight: '32px', fontSize: 'var(--text-small)' }}
                value={cm.proposed_citizen.aadhaar_last4 || ''}
                onChange={(e) =>
                  update({
                    citizen_match: {
                      ...cm,
                      proposed_citizen: {
                        ...cm.proposed_citizen!,
                        aadhaar_last4: e.target.value.replace(/\D/g, '').slice(0, 4),
                      },
                    },
                  })
                }
              />
            </div>
          </div>
        )}
      </div>
    );
  };

  const renderWorkSection = () => {
    if (!action.work_draft) return null;
    const wd = action.work_draft;

    return (
      <div
        style={{
          padding: '10px 12px',
          borderRadius: 'var(--radius-sm)',
          background: 'var(--bg-elevated)',
          border: '1px solid var(--border-subtle)',
          display: 'flex',
          flexDirection: 'column',
          gap: '8px',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '6px' }}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: 'var(--text-small)', fontWeight: 600 }}>
            <FileText size={14} style={{ color: 'var(--accent-text)' }} />
            e-Gram Service Application
          </span>
          {wd.portal_name && <Badge tone="accent" shape="tag">{wd.portal_name}</Badge>}
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(160px, 1fr))', gap: '8px' }}>
          <div>
            <label className="form-label" style={{ fontSize: 'var(--text-caption)', marginBottom: '2px' }}>
              Service Title *
            </label>
            <input
              type="text"
              className="form-control"
              style={{ minHeight: '32px', fontSize: 'var(--text-small)' }}
              value={wd.title}
              onChange={(e) => update({ work_draft: { ...wd, title: e.target.value } })}
            />
          </div>
          <div>
            <label className="form-label" style={{ fontSize: 'var(--text-caption)', marginBottom: '2px' }}>
              Agreed Fee (₹) *
            </label>
            <input
              type="number"
              step="0.01"
              min="0"
              className="form-control font-tabular"
              style={{ minHeight: '32px', fontSize: 'var(--text-small)', fontWeight: 700 }}
              value={paiseToRupees(wd.agreed_amount)}
              onChange={(e) => {
                const agreedPaise = rupeesToPaise(e.target.value);
                const nextWork = { ...wd, agreed_amount: agreedPaise };
                const nextPay = action.payment_split
                  ? {
                      ...action.payment_split,
                      total_amount: agreedPaise,
                      udhar_amount: Math.max(0, agreedPaise - action.payment_split.received_amount),
                    }
                  : undefined;
                update({ work_draft: nextWork, ...(nextPay ? { payment_split: nextPay } : {}) });
              }}
            />
          </div>
          <div>
            <label className="form-label" style={{ fontSize: 'var(--text-caption)', marginBottom: '2px' }}>
              Ack No / Receipt Ref
            </label>
            <input
              type="text"
              className="form-control"
              style={{ minHeight: '32px', fontSize: 'var(--text-small)' }}
              placeholder="Optional"
              value={wd.ack_no || ''}
              onChange={(e) => update({ work_draft: { ...wd, ack_no: e.target.value } })}
            />
          </div>
        </div>

        {/* Service Fee Split Breakdown */}
        <div
          style={{
            display: 'grid',
            gridTemplateColumns: 'repeat(4, minmax(0, 1fr))',
            gap: '6px',
            padding: '8px',
            borderRadius: 'var(--radius-xs)',
            background: 'var(--bg-surface)',
            border: '1px solid var(--border-subtle)',
            fontSize: 'var(--text-caption)',
          }}
        >
          <div>
            <div style={{ color: 'var(--text-muted)' }}>Citizen Fee</div>
            <div className="font-tabular" style={{ fontWeight: 700 }}>{formatINR(wd.agreed_amount)}</div>
          </div>
          <div>
            <div style={{ color: 'var(--text-muted)' }}>Portal Cost</div>
            <div className="font-tabular" style={{ fontWeight: 600 }}>{formatINR(wd.portal_cost)}</div>
          </div>
          <div>
            <div style={{ color: 'var(--text-muted)' }}>Panchayat Share</div>
            <div className="font-tabular" style={{ fontWeight: 600 }}>{formatINR(wd.panchayat_share)}</div>
          </div>
          <div>
            <div style={{ color: 'var(--text-muted)' }}>VCE Commission</div>
            <div className="font-tabular" style={{ fontWeight: 700, color: 'var(--revenue-text)' }}>
              {formatINR(wd.vce_commission)}
            </div>
          </div>
        </div>
      </div>
    );
  };

  const renderPaymentSection = () => {
    if (!action.payment_split) return null;
    const ps = action.payment_split;

    return (
      <div
        style={{
          padding: '10px 12px',
          borderRadius: 'var(--radius-sm)',
          background: 'var(--bg-elevated)',
          border: '1px solid var(--border-subtle)',
          display: 'flex',
          flexDirection: 'column',
          gap: '8px',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', flexWrap: 'wrap', gap: '6px' }}>
          <span style={{ display: 'inline-flex', alignItems: 'center', gap: '6px', fontSize: 'var(--text-small)', fontWeight: 600 }}>
            <CreditCard size={14} style={{ color: 'var(--revenue-text)' }} />
            Collection &amp; Udhar Split
          </span>
          <div style={{ display: 'flex', alignItems: 'center', gap: '6px' }}>
            <Badge tone={ps.received_amount > 0 ? 'revenue' : 'neutral'} shape="tag">
              {ps.payment_method}: {formatINR(ps.received_amount)}
            </Badge>
            {ps.udhar_amount > 0 && (
              <Badge tone="warning" shape="tag">
                Udhar: {formatINR(ps.udhar_amount)}
              </Badge>
            )}
          </div>
        </div>

        <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
          {PAYMENT_MODES.map((mode) => {
            const active = ps.payment_method.toLowerCase() === mode.toLowerCase();
            return (
              <button
                key={mode}
                type="button"
                onClick={() => {
                  if (mode === 'Udhar') {
                    update({
                      payment_split: {
                        ...ps,
                        payment_method: mode,
                        received_amount: 0,
                        udhar_amount: ps.total_amount,
                      },
                    });
                  } else {
                    update({
                      payment_split: {
                        ...ps,
                        payment_method: mode,
                      },
                    });
                  }
                }}
                style={{
                  padding: '4px 10px',
                  fontSize: 'var(--text-caption)',
                  fontWeight: 600,
                  borderRadius: 'var(--radius-full)',
                  border: `1px solid ${active ? 'var(--accent-solid)' : 'var(--border-input)'}`,
                  background: active ? 'var(--accent-subtle)' : 'var(--bg-surface)',
                  color: active ? 'var(--accent-text)' : 'var(--text-secondary)',
                  cursor: 'pointer',
                }}
              >
                {mode}
              </button>
            );
          })}
        </div>

        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(130px, 1fr))', gap: '8px' }}>
          <div>
            <label className="form-label" style={{ fontSize: 'var(--text-caption)', marginBottom: '2px' }}>
              Received Now (₹)
            </label>
            <input
              type="number"
              step="0.01"
              min="0"
              className="form-control font-tabular"
              style={{ minHeight: '32px', fontSize: 'var(--text-small)', fontWeight: 700 }}
              value={paiseToRupees(ps.received_amount)}
              onChange={(e) => {
                const recv = rupeesToPaise(e.target.value);
                const total = Math.max(ps.total_amount, recv);
                update({
                  payment_split: {
                    ...ps,
                    total_amount: total,
                    received_amount: recv,
                    udhar_amount: Math.max(0, total - recv),
                  },
                });
              }}
            />
          </div>
          <div>
            <label className="form-label" style={{ fontSize: 'var(--text-caption)', marginBottom: '2px' }}>
              Udhar / Pending (₹)
            </label>
            <input
              type="number"
              step="0.01"
              min="0"
              className="form-control font-tabular"
              style={{ minHeight: '32px', fontSize: 'var(--text-small)', fontWeight: 700 }}
              value={paiseToRupees(ps.udhar_amount)}
              onChange={(e) => {
                const udh = rupeesToPaise(e.target.value);
                const total = ps.received_amount + udh;
                update({
                  payment_split: {
                    ...ps,
                    total_amount: total,
                    udhar_amount: udh,
                  },
                  ...(action.work_draft ? { work_draft: { ...action.work_draft, agreed_amount: total } } : {}),
                });
              }}
            />
          </div>
          <div>
            <label className="form-label" style={{ fontSize: 'var(--text-caption)', marginBottom: '2px' }}>
              Txn / UPI Ref No
            </label>
            <input
              type="text"
              className="form-control"
              style={{ minHeight: '32px', fontSize: 'var(--text-small)' }}
              placeholder="UTR / Ref"
              value={ps.transaction_reference || ''}
              onChange={(e) =>
                update({ payment_split: { ...ps, transaction_reference: e.target.value || null } })
              }
            />
          </div>
          <div>
            <label className="form-label" style={{ fontSize: 'var(--text-caption)', marginBottom: '2px' }}>
              Date
            </label>
            <input
              type="date"
              className="form-control font-tabular"
              style={{ minHeight: '32px', fontSize: 'var(--text-small)' }}
              value={ps.payment_date || ''}
              onChange={(e) =>
                update({ payment_split: { ...ps, payment_date: e.target.value } })
              }
            />
          </div>
        </div>
      </div>
    );
  };

  const renderOtherDraftSections = () => {
    if (action.expense_draft) {
      const ed = action.expense_draft;
      return (
        <div
          style={{
            padding: '10px 12px',
            borderRadius: 'var(--radius-sm)',
            background: 'var(--bg-elevated)',
            border: '1px solid var(--border-subtle)',
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))',
            gap: '8px',
          }}
        >
          <div>
            <label className="form-label" style={{ fontSize: 'var(--text-caption)', marginBottom: '2px' }}>
              Expense Particulars *
            </label>
            <input
              type="text"
              className="form-control"
              style={{ minHeight: '32px', fontSize: 'var(--text-small)' }}
              value={ed.title}
              onChange={(e) => update({ expense_draft: { ...ed, title: e.target.value } })}
            />
          </div>
          <div>
            <label className="form-label" style={{ fontSize: 'var(--text-caption)', marginBottom: '2px' }}>
              Amount (₹) *
            </label>
            <input
              type="number"
              step="0.01"
              min="0"
              className="form-control font-tabular"
              style={{ minHeight: '32px', fontSize: 'var(--text-small)', fontWeight: 700 }}
              value={paiseToRupees(ed.amount)}
              onChange={(e) => update({ expense_draft: { ...ed, amount: rupeesToPaise(e.target.value) } })}
            />
          </div>
          <div>
            <label className="form-label" style={{ fontSize: 'var(--text-caption)', marginBottom: '2px' }}>
              Method
            </label>
            <select
              className="form-control"
              style={{ minHeight: '32px', fontSize: 'var(--text-small)' }}
              value={ed.payment_method}
              onChange={(e) => update({ expense_draft: { ...ed, payment_method: e.target.value } })}
            >
              <option value="Cash">Cash</option>
              <option value="UPI">UPI</option>
              <option value="Bank Transfer">Bank Transfer</option>
            </select>
          </div>
          <div>
            <label className="form-label" style={{ fontSize: 'var(--text-caption)', marginBottom: '2px' }}>
              Expense Date
            </label>
            <input
              type="date"
              className="form-control font-tabular"
              style={{ minHeight: '32px', fontSize: 'var(--text-small)' }}
              value={ed.expense_date}
              onChange={(e) => update({ expense_draft: { ...ed, expense_date: e.target.value } })}
            />
          </div>
        </div>
      );
    }

    if (action.wallet_topup_draft) {
      const wt = action.wallet_topup_draft;
      return (
        <div
          style={{
            padding: '10px 12px',
            borderRadius: 'var(--radius-sm)',
            background: 'var(--bg-elevated)',
            border: '1px solid var(--border-subtle)',
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))',
            gap: '8px',
          }}
        >
          <div>
            <label className="form-label" style={{ fontSize: 'var(--text-caption)', marginBottom: '2px' }}>
              <Wallet size={12} style={{ marginRight: 4 }} /> Portal Wallet *
            </label>
            <select
              className="form-control"
              style={{ minHeight: '32px', fontSize: 'var(--text-small)' }}
              value={wt.wallet_id ?? ''}
              onChange={(e) => {
                const wid = Number(e.target.value);
                const w = wallets.find((item) => item.id === wid);
                update({
                  wallet_topup_draft: {
                    ...wt,
                    wallet_id: wid || null,
                    portal_name: w?.portal_name || wt.portal_name,
                  },
                });
              }}
            >
              <option value="">-- Select Wallet --</option>
              {wallets.map((w) => (
                <option key={w.id} value={w.id}>
                  {w.portal_name} ({formatINR(w.current_balance ?? w.balance ?? 0)})
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="form-label" style={{ fontSize: 'var(--text-caption)', marginBottom: '2px' }}>
              Recharge Amount (₹) *
            </label>
            <input
              type="number"
              step="0.01"
              min="0"
              className="form-control font-tabular"
              style={{ minHeight: '32px', fontSize: 'var(--text-small)', fontWeight: 700 }}
              value={paiseToRupees(wt.amount)}
              onChange={(e) => update({ wallet_topup_draft: { ...wt, amount: rupeesToPaise(e.target.value) } })}
            />
          </div>
          <div>
            <label className="form-label" style={{ fontSize: 'var(--text-caption)', marginBottom: '2px' }}>
              Reference No
            </label>
            <input
              type="text"
              className="form-control"
              style={{ minHeight: '32px', fontSize: 'var(--text-small)' }}
              value={wt.reference_no || ''}
              onChange={(e) => update({ wallet_topup_draft: { ...wt, reference_no: e.target.value || null } })}
            />
          </div>
        </div>
      );
    }

    if (action.remittance_draft) {
      const rm = action.remittance_draft;
      return (
        <div
          style={{
            padding: '10px 12px',
            borderRadius: 'var(--radius-sm)',
            background: 'var(--bg-elevated)',
            border: '1px solid var(--border-subtle)',
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(150px, 1fr))',
            gap: '8px',
          }}
        >
          <div>
            <label className="form-label" style={{ fontSize: 'var(--text-caption)', marginBottom: '2px' }}>
              <Landmark size={12} style={{ marginRight: 4 }} /> Remittance (₹) *
            </label>
            <input
              type="number"
              step="0.01"
              min="0"
              className="form-control font-tabular"
              style={{ minHeight: '32px', fontSize: 'var(--text-small)', fontWeight: 700 }}
              value={paiseToRupees(rm.amount)}
              onChange={(e) => update({ remittance_draft: { ...rm, amount: rupeesToPaise(e.target.value) } })}
            />
          </div>
          <div>
            <label className="form-label" style={{ fontSize: 'var(--text-caption)', marginBottom: '2px' }}>
              Talati Receipt No *
            </label>
            <input
              type="text"
              className="form-control"
              style={{ minHeight: '32px', fontSize: 'var(--text-small)' }}
              value={rm.talati_receipt_no}
              onChange={(e) => update({ remittance_draft: { ...rm, talati_receipt_no: e.target.value } })}
            />
          </div>
          <div>
            <label className="form-label" style={{ fontSize: 'var(--text-caption)', marginBottom: '2px' }}>
              Remittance Date
            </label>
            <input
              type="date"
              className="form-control font-tabular"
              style={{ minHeight: '32px', fontSize: 'var(--text-small)' }}
              value={rm.remittance_date}
              onChange={(e) => update({ remittance_draft: { ...rm, remittance_date: e.target.value } })}
            />
          </div>
        </div>
      );
    }

    if (action.dept_order_draft) {
      const d = action.dept_order_draft;
      return (
        <div
          style={{
            padding: '10px 12px',
            borderRadius: 'var(--radius-sm)',
            background: 'var(--bg-elevated)',
            border: '1px solid var(--border-subtle)',
            display: 'grid',
            gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))',
            gap: '8px',
          }}
        >
          <div>
            <label className="form-label" style={{ fontSize: 'var(--text-caption)', marginBottom: '2px' }}>
              Department
            </label>
            <input
              type="text"
              className="form-control"
              style={{ minHeight: '32px', fontSize: 'var(--text-small)' }}
              value={d.dept_name}
              onChange={(e) => update({ dept_order_draft: { ...d, dept_name: e.target.value } })}
            />
          </div>
          <div>
            <label className="form-label" style={{ fontSize: 'var(--text-caption)', marginBottom: '2px' }}>
              Scheme Name
            </label>
            <input
              type="text"
              className="form-control"
              style={{ minHeight: '32px', fontSize: 'var(--text-small)' }}
              value={d.scheme_name}
              onChange={(e) => update({ dept_order_draft: { ...d, scheme_name: e.target.value } })}
            />
          </div>
          <div>
            <label className="form-label" style={{ fontSize: 'var(--text-caption)', marginBottom: '2px' }}>
              Completed Units
            </label>
            <input
              type="number"
              min="0"
              className="form-control font-tabular"
              style={{ minHeight: '32px', fontSize: 'var(--text-small)' }}
              value={d.completed_units}
              onChange={(e) => update({ dept_order_draft: { ...d, completed_units: Number(e.target.value) || 0 } })}
            />
          </div>
          <div>
            <label className="form-label" style={{ fontSize: 'var(--text-caption)', marginBottom: '2px' }}>
              Unit Rate (₹)
            </label>
            <input
              type="number"
              step="0.01"
              min="0"
              className="form-control font-tabular"
              style={{ minHeight: '32px', fontSize: 'var(--text-small)' }}
              value={paiseToRupees(d.unit_rate)}
              onChange={(e) => update({ dept_order_draft: { ...d, unit_rate: rupeesToPaise(e.target.value) } })}
            />
          </div>
        </div>
      );
    }

    return null;
  };

  return (
    <div
      className="card"
      style={{
        borderColor: hasErrors
          ? 'var(--expense-border)'
          : action.confirmed
          ? 'var(--revenue-border)'
          : 'var(--border-default)',
      }}
    >
      <div
        className="card-header"
        style={{
          padding: '10px 14px',
          background: action.confirmed ? 'var(--bg-elevated)' : 'var(--bg-surface)',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
          <input
            type="checkbox"
            checked={action.confirmed}
            onChange={(e) => update({ confirmed: e.target.checked })}
            aria-label={`Confirm action ${index + 1}`}
            style={{ width: '16px', height: '16px', cursor: 'pointer', accentColor: 'var(--accent-solid)' }}
          />
          <span style={{ fontWeight: 700, fontSize: 'var(--text-body)' }}>
            #{index + 1} {action.label}
          </span>
          <Badge tone="accent" shape="tag">
            {action.action_type.replace(/_/g, ' ')}
          </Badge>
          <Badge tone={confidencePct >= 75 ? 'revenue' : 'warning'} shape="tag">
            {confidencePct}% match
          </Badge>
        </div>
        {action.confirmed && (
          <Badge tone="revenue" dot>
            <CheckCircle2 size={12} /> Ready to Save
          </Badge>
        )}
      </div>

      <div className="card-body" style={{ padding: '12px 14px', display: 'flex', flexDirection: 'column', gap: '10px' }}>
        {action.warnings.length > 0 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
            {action.warnings.map((w, wi) => {
              const isErr = w.severity === 'error';
              return (
                <div
                  key={`${w.code}-${wi}`}
                  role="alert"
                  style={{
                    display: 'flex',
                    alignItems: 'flex-start',
                    gap: '8px',
                    padding: '8px 10px',
                    borderRadius: 'var(--radius-sm)',
                    fontSize: 'var(--text-small)',
                    background: isErr ? 'var(--expense-subtle)' : 'var(--warning-subtle)',
                    border: `1px solid ${isErr ? 'var(--expense-border)' : 'var(--warning-border)'}`,
                    color: isErr ? 'var(--expense-text)' : 'var(--warning-text)',
                  }}
                >
                  {isErr ? <ShieldAlert size={15} style={{ flexShrink: 0, marginTop: '2px' }} /> : <AlertTriangle size={15} style={{ flexShrink: 0, marginTop: '2px' }} />}
                  <span>
                    <strong>{w.code}:</strong> {w.message}
                  </span>
                </div>
              );
            })}
          </div>
        )}

        {renderCitizenSection()}
        {renderWorkSection()}
        {renderPaymentSection()}
        {renderOtherDraftSections()}
      </div>
    </div>
  );
};
