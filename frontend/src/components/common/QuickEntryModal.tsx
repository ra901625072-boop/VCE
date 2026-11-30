import React, { useMemo, useState } from 'react';
import { Modal } from './Modal';
import { Button } from './Button';
import { Tabs } from './Tabs';
import { Combobox } from './FormControls';
import { FileText, ArrowDownLeft, ArrowUpRight, Sparkles } from 'lucide-react';
import { useQueryClient, useQuery, useMutation } from '@tanstack/react-query';
import { vceApi, peopleApi, workApi, paymentsApi, expensesApi, rupeesToPaise, formatINR } from '../../api/client';
import { useToast } from '../../context/ToastContext';
import { AISmartCopilotPanel } from '../ai/AISmartCopilotPanel';

interface QuickEntryModalProps {
  isOpen: boolean;
  onClose: () => void;
  initialService?: string;
}

export const QuickEntryModal: React.FC<QuickEntryModalProps> = ({ isOpen, onClose, initialService }) => {
  const [tab, setTab] = useState<'app' | 'payment' | 'expense' | 'ai'>('app');
  const toast = useToast();
  const queryClient = useQueryClient();

  const { data: citizens = [] } = useQuery({
    queryKey: ['citizens'],
    queryFn: () => peopleApi.getAll(),
    enabled: isOpen,
  });

  const { data: services = [] } = useQuery({
    queryKey: ['services-catalog'],
    queryFn: () => vceApi.getServicesCatalog(),
    enabled: isOpen,
  });

  const [citizenId, setCitizenId] = useState<number | ''>('');
  const [serviceId, setServiceId] = useState<string>('');
  const [appPaymentMode, setAppPaymentMode] = useState<string>('Cash');

  React.useEffect(() => {
    if (isOpen && initialService && services.length > 0) {
      const match = services.find((s) => s.title.toLowerCase().includes(initialService.toLowerCase()));
      if (match) setServiceId(match.id);
    }
  }, [isOpen, initialService, services]);

  const [payCitizenId, setPayCitizenId] = useState<number | ''>('');
  const [payAmount, setPayAmount] = useState<string>('');
  const [payMethod, setPayMethod] = useState<string>('Cash');

  const [expTitle, setExpTitle] = useState<string>('');
  const [expAmount, setExpAmount] = useState<string>('');
  const [expMethod, setExpMethod] = useState<string>('Cash');

  const citizenOptions = useMemo(
    () =>
      citizens.map((c) => ({
        value: c.id,
        label: c.name,
        sublabel: [c.village, c.phone, c.total_pending ? `Udhar: ${formatINR(c.total_pending)}` : '']
          .filter(Boolean)
          .join(' • '),
        keywords: `${c.name} ${c.phone || ''} ${c.village || ''} ${c.khata_no || ''}`,
      })),
    [citizens]
  );

  const serviceOptions = useMemo(
    () =>
      services.map((s) => ({
        value: s.id,
        label: `${s.title} (${formatINR(s.citizen_fee)})`,
        sublabel: `${s.portal} • ${s.category}`,
        keywords: `${s.title} ${s.portal} ${s.category}`,
      })),
    [services]
  );

  const createAppMutation = useMutation({
    mutationFn: async () => {
      const selectedService = services.find((s) => s.id === serviceId);
      if (!selectedService || !citizenId) throw new Error('Please select both citizen and service.');

      return workApi.create({
        person_id: Number(citizenId),
        title: selectedService.title,
        category: selectedService.category,
        agreed_amount: selectedService.citizen_fee,
        received_amount: appPaymentMode === 'Udhar' ? 0 : selectedService.citizen_fee,
        pending_amount: appPaymentMode === 'Udhar' ? selectedService.citizen_fee : 0,
        status: 'Received',
        portal_name: selectedService.portal,
        portal_cost: selectedService.portal_deduction,
        panchayat_share: selectedService.panchayat_share,
        vce_commission: selectedService.vce_commission,
        payment_mode: appPaymentMode,
      });
    },
    onSuccess: () => {
      toast.success('Service application recorded successfully.');
      queryClient.invalidateQueries({ queryKey: ['work'] });
      queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      queryClient.invalidateQueries({ queryKey: ['rojmel'] });
      onClose();
    },
    onError: (err: any) => toast.error(err.message || 'Failed to create application'),
  });

  const createPaymentMutation = useMutation({
    mutationFn: async () => {
      if (!payCitizenId || !payAmount) throw new Error('Citizen and amount are required.');
      return paymentsApi.create({
        person_id: Number(payCitizenId),
        amount: rupeesToPaise(payAmount),
        payment_method: payMethod,
        payment_date: new Date().toISOString().split('T')[0],
        notes: 'Direct settlement',
      });
    },
    onSuccess: () => {
      toast.success('Payment recorded successfully.');
      queryClient.invalidateQueries({ queryKey: ['citizens'] });
      queryClient.invalidateQueries({ queryKey: ['transactions'] });
      queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      queryClient.invalidateQueries({ queryKey: ['rojmel'] });
      onClose();
    },
    onError: (err: any) => toast.error(err.message || 'Failed to record payment'),
  });

  const createExpenseMutation = useMutation({
    mutationFn: async () => {
      if (!expTitle || !expAmount) throw new Error('Expense particulars and amount are required.');
      return expensesApi.create({
        title: expTitle,
        amount: rupeesToPaise(expAmount),
        payment_method: expMethod,
        expense_date: new Date().toISOString().split('T')[0],
      });
    },
    onSuccess: () => {
      toast.success('Expense recorded successfully.');
      queryClient.invalidateQueries({ queryKey: ['expenses'] });
      queryClient.invalidateQueries({ queryKey: ['transactions'] });
      queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      queryClient.invalidateQueries({ queryKey: ['rojmel'] });
      onClose();
    },
    onError: (err: any) => toast.error(err.message || 'Failed to record expense'),
  });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (tab === 'app') createAppMutation.mutate();
    else if (tab === 'payment') createPaymentMutation.mutate();
    else createExpenseMutation.mutate();
  };

  const isSubmitting =
    createAppMutation.isPending || createPaymentMutation.isPending || createExpenseMutation.isPending;

  const renderModeRadioGroup = (
    name: string,
    modes: string[],
    selected: string,
    onSelect: (m: string) => void
  ) => (
    <div style={{ display: 'flex', gap: '8px' }}>
      {modes.map((mode) => {
        const active = selected === mode;
        return (
          <label
            key={mode}
            style={{
              flex: 1,
              minHeight: '40px',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
              padding: '0 10px',
              borderRadius: 'var(--radius-sm)',
              backgroundColor: active ? 'var(--accent-subtle)' : 'var(--bg-input)',
              border: `1px solid ${active ? 'var(--accent-solid)' : 'var(--border-input)'}`,
              color: active ? 'var(--accent-text)' : 'var(--text-secondary)',
              fontSize: 'var(--text-small)',
              fontWeight: 600,
              cursor: 'pointer',
            }}
          >
            <input
              type="radio"
              name={name}
              value={mode}
              checked={active}
              onChange={() => onSelect(mode)}
              style={{ position: 'absolute', opacity: 0, width: 1, height: 1 }}
            />
            {mode}
          </label>
        );
      })}
    </div>
  );

  return (
    <Modal isOpen={isOpen} onClose={onClose} title="Quick Ledger Entry" subtitle="Fast counter entry for tokens, receipts, expenses, or AI Smart Entry" size={tab === 'ai' ? 'xl' : 'md'}>
      <Tabs
        ariaLabel="Quick entry type"
        value={tab}
        onChange={setTab}
        className="mb-4"
        options={[
          { value: 'app', label: 'New Token', icon: <FileText size={14} /> },
          { value: 'payment', label: 'Receive Fee', icon: <ArrowDownLeft size={14} /> },
          { value: 'expense', label: 'Expense', icon: <ArrowUpRight size={14} /> },
          { value: 'ai', label: 'AI Smart Entry', icon: <Sparkles size={14} /> },
        ]}
      />

      {tab === 'ai' ? (
        <div style={{ marginTop: '16px' }}>
          <AISmartCopilotPanel onClose={onClose} compact />
        </div>
      ) : (
      <form onSubmit={handleSubmit} style={{ display: 'flex', flexDirection: 'column', gap: '12px', marginTop: '16px' }}>
        {tab === 'app' && (
          <>
            <Combobox
              label="Citizen / Farmer"
              gujaratiLabel="નાગરિક"
              placeholder="Search name, village, or phone..."
              options={citizenOptions}
              value={citizenId}
              onChange={(val) => setCitizenId(val === '' ? '' : Number(val))}
              required
            />
            <Combobox
              label="e-Gram Service / Portal"
              gujaratiLabel="સેવા"
              placeholder="Search service or portal..."
              options={serviceOptions}
              value={serviceId}
              onChange={(val) => setServiceId(String(val))}
              required
            />
            <div className="form-group" style={{ marginBottom: 0 }}>
              <span className="form-label">Payment Mode *</span>
              {renderModeRadioGroup('appPaymentMode', ['Cash', 'UPI', 'Udhar'], appPaymentMode, setAppPaymentMode)}
            </div>
          </>
        )}

        {tab === 'payment' && (
          <>
            <Combobox
              label="Citizen"
              gujaratiLabel="નાગરિક"
              placeholder="Search citizen by name or phone..."
              options={citizenOptions}
              value={payCitizenId}
              onChange={(val) => setPayCitizenId(val === '' ? '' : Number(val))}
              required
            />
            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label" htmlFor="qe-pay-amt">
                Amount (₹) *
              </label>
              <input
                id="qe-pay-amt"
                type="number"
                step="0.01"
                min="1"
                className="form-control font-tabular"
                placeholder="0.00"
                value={payAmount}
                onChange={(e) => setPayAmount(e.target.value)}
                required
                style={{ fontWeight: 700 }}
              />
            </div>
            <div className="form-group" style={{ marginBottom: 0 }}>
              <span className="form-label">Method *</span>
              {renderModeRadioGroup('payMethod', ['Cash', 'UPI', 'Bank Transfer'], payMethod, setPayMethod)}
            </div>
          </>
        )}

        {tab === 'expense' && (
          <>
            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label" htmlFor="qe-exp-title">
                Expense Particulars *
              </label>
              <input
                id="qe-exp-title"
                type="text"
                className="form-control"
                placeholder="e.g. A4 Paper Rim, Toner Refill, Internet"
                value={expTitle}
                onChange={(e) => setExpTitle(e.target.value)}
                required
              />
            </div>
            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label" htmlFor="qe-exp-amt">
                Amount (₹) *
              </label>
              <input
                id="qe-exp-amt"
                type="number"
                step="0.01"
                min="1"
                className="form-control font-tabular"
                placeholder="0.00"
                value={expAmount}
                onChange={(e) => setExpAmount(e.target.value)}
                required
                style={{ fontWeight: 700 }}
              />
            </div>
            <div className="form-group" style={{ marginBottom: 0 }}>
              <span className="form-label">Payment Method *</span>
              {renderModeRadioGroup('expMethod', ['Cash', 'UPI'], expMethod, setExpMethod)}
            </div>
          </>
        )}

        <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px', marginTop: '8px' }}>
          <Button variant="secondary" type="button" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="primary" type="submit" loading={isSubmitting}>
            Save Entry
          </Button>
        </div>
      </form>
      )}
    </Modal>
  );
};
