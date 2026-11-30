import React, { useEffect, useMemo, useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  Search,
  Plus,
  BookOpen,
  Pencil,
  Trash2,
  MessageSquare,
  X,
} from 'lucide-react';
import { peopleApi, paymentsApi, formatINR, rupeesToPaise } from '../api/client';
import { Citizen } from '../types';
import { useToast } from '../context/ToastContext';
import { Skeleton } from '../components/common/Skeleton';
import { Modal } from '../components/common/Modal';
import { ConfirmDialog } from '../components/common/ConfirmDialog';
import { Button } from '../components/common/Button';
import { Badge } from '../components/common/Badge';
import { EmptyState } from '../components/common/EmptyState';
import { ErrorState } from '../components/common/ErrorState';
import { Pagination } from '../components/common/Pagination';

const PAGE_SIZE = 25;

export const CitizensPage: React.FC = () => {
  const [search, setSearch] = useState('');
  const [typeFilter, setTypeFilter] = useState('');
  const [onlyUdhar, setOnlyUdhar] = useState(false);
  const [page, setPage] = useState(1);

  const [isAddModalOpen, setIsAddModalOpen] = useState(false);
  const [editingCitizen, setEditingCitizen] = useState<Citizen | null>(null);
  const [selectedCitizen, setSelectedCitizen] = useState<Citizen | null>(null);
  const [isKhataModalOpen, setIsKhataModalOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<Citizen | null>(null);
  const [payAmount, setPayAmount] = useState('');
  const [payMethod, setPayMethod] = useState('Cash');

  const toast = useToast();
  const queryClient = useQueryClient();

  const { data: citizens = [], isLoading, isError, error, refetch } = useQuery({
    queryKey: ['citizens', search, typeFilter, onlyUdhar],
    queryFn: () =>
      peopleApi.getAll({
        query: search || undefined,
        type: typeFilter || undefined,
        only_udhar: onlyUdhar,
      }),
    placeholderData: (previousData) => previousData,
  });

  useEffect(() => {
    setPage(1);
  }, [search, typeFilter, onlyUdhar]);

  const paginatedCitizens = useMemo(() => {
    const start = (page - 1) * PAGE_SIZE;
    return citizens.slice(start, start + PAGE_SIZE);
  }, [citizens, page]);

  const totalVillageUdhar = citizens.reduce((acc, c) => acc + (c.total_pending || 0), 0);

  const [formData, setFormData] = useState({
    name: '',
    phone: '',
    village: 'Pali',
    faliyu: '',
    khata_no: '',
    ration_card_no: '',
    citizen_type: 'Farmer',
    notes: '',
  });

  const openAddModal = () => {
    setEditingCitizen(null);
    setFormData({
      name: '',
      phone: '',
      village: 'Pali',
      faliyu: '',
      khata_no: '',
      ration_card_no: '',
      citizen_type: 'Farmer',
      notes: '',
    });
    setIsAddModalOpen(true);
  };

  const openEditModal = (citizen: Citizen) => {
    setEditingCitizen(citizen);
    setFormData({
      name: citizen.name || '',
      phone: citizen.phone || '',
      village: citizen.village || 'Pali',
      faliyu: citizen.faliyu || '',
      khata_no: citizen.khata_no || '',
      ration_card_no: citizen.ration_card_no || '',
      citizen_type: citizen.citizen_type || 'Farmer',
      notes: citizen.notes || '',
    });
    setIsAddModalOpen(true);
  };

  const openKhataLedger = (citizen: Citizen) => {
    setSelectedCitizen(citizen);
    setPayAmount(citizen.total_pending ? (citizen.total_pending / 100).toFixed(2) : '');
    setIsKhataModalOpen(true);
  };

  const saveMutation = useMutation({
    mutationFn: async () => {
      if (!formData.name.trim()) throw new Error('Citizen name is required.');
      if (editingCitizen) return peopleApi.update(editingCitizen.id, formData);
      return peopleApi.create(formData);
    },
    onSuccess: () => {
      toast.success(editingCitizen ? 'Citizen record updated.' : 'New citizen registered.');
      queryClient.invalidateQueries({ queryKey: ['citizens'] });
      setIsAddModalOpen(false);
    },
    onError: (err: any) => toast.error(err.message || 'Failed to save citizen'),
  });

  const deleteMutation = useMutation({
    mutationFn: async (id: number) => peopleApi.delete(id),
    onSuccess: () => {
      toast.success('Citizen record removed.');
      queryClient.invalidateQueries({ queryKey: ['citizens'] });
      setDeleteTarget(null);
    },
    onError: (err: any) => toast.error(err.message || 'Failed to delete citizen'),
  });

  const recordPaymentMutation = useMutation({
    mutationFn: async () => {
      if (!selectedCitizen || !payAmount) throw new Error('Payment amount is required.');
      return paymentsApi.create({
        person_id: selectedCitizen.id,
        amount: rupeesToPaise(payAmount),
        payment_method: payMethod,
        notes: `Khata Udhar settlement by ${selectedCitizen.name}`,
      });
    },
    onSuccess: () => {
      toast.success('Udhar settlement payment recorded.');
      queryClient.invalidateQueries({ queryKey: ['citizens'] });
      queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      queryClient.invalidateQueries({ queryKey: ['rojmel'] });
      setIsKhataModalOpen(false);
      setPayAmount('');
    },
    onError: (err: any) => toast.error(err.message || 'Payment recording failed'),
  });

  return (
    <>
      <div className="card" style={{ marginBottom: '20px' }}>
        <div
          className="card-body filter-bar-shell"
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            gap: '12px',
            alignItems: 'center',
            justifyContent: 'space-between',
          }}
        >
          <div style={{ flex: 1, minWidth: '240px', position: 'relative' }}>
            <Search
              size={15}
              style={{ position: 'absolute', left: '12px', top: '50%', transform: 'translateY(-50%)', color: 'var(--text-subtle)', pointerEvents: 'none' }}
            />
            <input
              type="text"
              id="people-search-input"
              aria-label="Search citizens"
              className="form-control"
              placeholder="Search name, village, mobile, or land khata number..."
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

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '10px', alignItems: 'center' }}>
            <select
              id="people-type-filter"
              aria-label="Filter by citizen category"
              className="form-select"
              value={typeFilter}
              onChange={(e) => setTypeFilter(e.target.value)}
              style={{ width: 'auto', minWidth: '150px' }}
            >
              <option value="">All Categories</option>
              <option value="Farmer">Farmer (ખેડૂત)</option>
              <option value="Pensioner">Pensioner (પેન્શનર)</option>
              <option value="Student">Student (વિદ્યાર્થી)</option>
              <option value="General">General Citizen</option>
            </select>

            <label
              style={{
                display: 'inline-flex',
                alignItems: 'center',
                gap: '8px',
                fontSize: 'var(--text-small)',
                cursor: 'pointer',
                whiteSpace: 'nowrap',
                padding: '0 12px',
                background: onlyUdhar ? 'var(--expense-subtle)' : 'var(--bg-elevated)',
                border: `1px solid ${onlyUdhar ? 'var(--expense-border)' : 'var(--border-default)'}`,
                borderRadius: 'var(--radius-sm)',
                minHeight: 'var(--density-input-h)',
              }}
            >
              <input
                type="checkbox"
                id="check-only-udhar"
                checked={onlyUdhar}
                onChange={(e) => setOnlyUdhar(e.target.checked)}
                style={{ cursor: 'pointer' }}
              />
              <span style={{ color: 'var(--expense-text)', fontWeight: 600 }}>Only Pending Udhar</span>
            </label>
          </div>
        </div>
      </div>

      {isError && citizens.length === 0 ? (
        <ErrorState
          title="Could not load citizens directory"
          message={(error as Error)?.message || 'Check your server connection and retry.'}
          onRetry={() => refetch()}
        />
      ) : (
        <div className="card">
          <div className="card-header">
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <h2 className="card-title">Citizens Directory</h2>
              <Badge tone="neutral" shape="tag" className="font-tabular">
                <span id="people-count-badge">{citizens.length} Citizens</span>
              </Badge>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px', flexWrap: 'wrap' }}>
              <Badge tone={totalVillageUdhar > 0 ? 'expense' : 'revenue'} shape="tag" className="font-tabular">
                <span id="total-village-udhar-badge">Total Udhar: {formatINR(totalVillageUdhar)}</span>
              </Badge>
              <Button
                id="btn-add-person-top"
                variant="primary"
                size="sm"
                icon={<Plus size={14} strokeWidth={2.25} />}
                onClick={openAddModal}
              >
                Add Citizen
              </Button>
            </div>
          </div>

          <div className="table-container hide-on-mobile">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col" style={{ minWidth: '180px' }}>Citizen Name &amp; Type</th>
                  <th scope="col" style={{ minWidth: '130px' }}>Village / Faliyu</th>
                  <th scope="col" style={{ width: '145px' }}>Mobile No.</th>
                  <th scope="col" style={{ minWidth: '150px' }}>Land Khata / Ration</th>
                  <th scope="col" style={{ width: '95px', textAlign: 'center' }}>Services</th>
                  <th scope="col" style={{ width: '105px', textAlign: 'right' }}>Total Fee</th>
                  <th scope="col" style={{ width: '105px', textAlign: 'right' }}>Received</th>
                  <th scope="col" style={{ width: '120px', textAlign: 'right' }}>Udhar Balance</th>
                  <th scope="col" style={{ width: '175px', textAlign: 'right' }}>Actions</th>
                </tr>
              </thead>
              <tbody id="people-table-body">
                {isLoading && citizens.length === 0 ? (
                  Array.from({ length: 6 }).map((_, rIdx) => (
                    <tr key={rIdx} className="skeleton-row" aria-hidden="true">
                      <td><Skeleton width="140px" height="14px" variant="text" /></td>
                      <td><Skeleton width="100px" height="14px" variant="text" /></td>
                      <td><Skeleton width="95px" height="14px" variant="text" /></td>
                      <td><Skeleton width="105px" height="14px" variant="text" /></td>
                      <td><Skeleton width="45px" height="20px" variant="rounded" style={{ margin: '0 auto' }} /></td>
                      <td><Skeleton width="60px" height="14px" variant="text" style={{ marginLeft: 'auto' }} /></td>
                      <td><Skeleton width="60px" height="14px" variant="text" style={{ marginLeft: 'auto' }} /></td>
                      <td><Skeleton width="65px" height="14px" variant="text" style={{ marginLeft: 'auto' }} /></td>
                      <td><Skeleton width="110px" height="28px" variant="rounded" style={{ marginLeft: 'auto' }} /></td>
                    </tr>
                  ))
                ) : paginatedCitizens.length === 0 ? (
                  <tr>
                    <td colSpan={9} style={{ padding: 0 }}>
                      <EmptyState
                        title="No citizen records found"
                        gujaratiTitle="નાગરિક નોંધ મળી નથી"
                        description="Clear search filters or register a new village resident."
                        actionText="Add Citizen"
                        onAction={openAddModal}
                      />
                    </td>
                  </tr>
                ) : (
                  paginatedCitizens.map((p) => {
                    const pending = p.total_pending || 0;
                    const isFarmer = (p.citizen_type || '').toLowerCase().includes('farmer');
                    const cleanPhone = (p.phone || '').replace(/[^0-9]/g, '');

                    return (
                      <tr key={p.id} data-person-id={p.id}>
                        <td>
                          <div className="font-gujarati" style={{ fontWeight: 600, color: 'var(--text-primary)' }}>
                            {p.name}
                          </div>
                          <Badge tone={isFarmer ? 'revenue' : 'neutral'} shape="tag" style={{ fontSize: '11px', marginTop: '4px' }}>
                            {p.citizen_type || 'General'}
                          </Badge>
                        </td>
                        <td style={{ fontSize: 'var(--text-small)', color: 'var(--text-muted)' }}>
                          {p.village || 'Main Village'}
                          {p.faliyu ? ` • ${p.faliyu}` : ''}
                        </td>
                        <td className="font-tabular" style={{ fontSize: 'var(--text-small)' }}>
                          {p.phone ? (
                            <div style={{ display: 'inline-flex', alignItems: 'center', gap: '8px' }}>
                              <a href={`tel:${p.phone}`} style={{ color: 'var(--text-secondary)' }}>
                                {p.phone}
                              </a>
                              {cleanPhone.length >= 10 && pending > 0 && (
                                <a
                                  href={`https://wa.me/91${cleanPhone}?text=${encodeURIComponent(
                                    `Hello ${p.name}, your pending balance at Gram Panchayat e-Gram Center is ${formatINR(pending)}. Please arrange for settlement.`
                                  )}`}
                                  target="_blank"
                                  rel="noreferrer"
                                  title="Send WhatsApp Udhar Reminder"
                                  aria-label={`WhatsApp reminder to ${p.name}`}
                                  style={{ color: 'var(--revenue-text)', display: 'inline-flex', alignItems: 'center' }}
                                >
                                  <MessageSquare size={14} />
                                </a>
                              )}
                            </div>
                          ) : (
                            '—'
                          )}
                        </td>
                        <td style={{ fontSize: 'var(--text-small)', color: 'var(--text-muted)' }}>
                          {p.khata_no && (
                            <div className="font-mono">
                              Khata: <strong style={{ color: 'var(--text-primary)' }}>{p.khata_no}</strong>
                            </div>
                          )}
                          {p.ration_card_no && <div className="font-mono">Ration: {p.ration_card_no}</div>}
                          {!p.khata_no && !p.ration_card_no && '—'}
                        </td>
                        <td style={{ textAlign: 'center' }}>
                          <Badge tone={(p.active_work_count || 0) > 0 ? 'warning' : 'revenue'} shape="tag" className="font-tabular">
                            {p.active_work_count || 0} / {p.work_count || 0}
                          </Badge>
                        </td>
                        <td className="font-tabular" style={{ textAlign: 'right', fontWeight: 600 }}>
                          {formatINR(p.total_agreed || 0)}
                        </td>
                        <td className="font-tabular" style={{ textAlign: 'right', color: 'var(--revenue-text)', fontWeight: 600 }}>
                          {formatINR(p.total_received || 0)}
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
                        <td style={{ textAlign: 'right', whiteSpace: 'nowrap' }}>
                          <div className="table-actions">
                            <Button
                              variant="secondary"
                              size="sm"
                              icon={<BookOpen size={13} />}
                              onClick={() => openKhataLedger(p)}
                            >
                              Ledger
                            </Button>
                            <Button
                              variant="ghost"
                              size="icon"
                              icon={<Pencil size={14} />}
                              onClick={() => openEditModal(p)}
                              aria-label={`Edit ${p.name}`}
                            />
                            <Button
                              variant="ghost"
                              size="icon"
                              icon={<Trash2 size={14} style={{ color: 'var(--expense-text)' }} />}
                              onClick={() => setDeleteTarget(p)}
                              aria-label={`Delete ${p.name}`}
                            />
                          </div>
                        </td>
                      </tr>
                    );
                  })
                )}
              </tbody>
            </table>
          </div>

          <div className="mobile-card-list show-on-mobile-only" style={{ padding: '12px' }}>
            {isLoading && citizens.length === 0 ? (
              Array.from({ length: 4 }).map((_, i) => (
                <div className="mobile-card" key={i} style={{ minHeight: '110px' }} aria-hidden="true">
                  <Skeleton width="70%" height="16px" variant="text" />
                  <Skeleton width="45%" height="13px" variant="text" />
                </div>
              ))
            ) : paginatedCitizens.length === 0 ? (
              <EmptyState title="No citizen records found" actionText="Add Citizen" onAction={openAddModal} />
            ) : (
              paginatedCitizens.map((p) => {
                const pending = p.total_pending || 0;
                const isFarmer = (p.citizen_type || '').toLowerCase().includes('farmer');
                const cleanPhone = (p.phone || '').replace(/[^0-9]/g, '');

                return (
                  <div className="mobile-card" key={p.id}>
                    <div className="mobile-card-header">
                      <div className="mobile-card-title-group">
                        <div className="mobile-card-title">{p.name}</div>
                        <div className="mobile-card-subtitle">
                          <span>{p.village || 'Main Village'}</span>
                          {p.phone && <span className="font-tabular">• {p.phone}</span>}
                        </div>
                      </div>
                      <Badge tone={isFarmer ? 'revenue' : 'neutral'} shape="tag">
                        {p.citizen_type || 'General'}
                      </Badge>
                    </div>
                    <div className="mobile-card-body">
                      <div className="mobile-card-metric-row">
                        <div>
                          <div className="mobile-card-metric-label">Services</div>
                          <div className="mobile-card-metric-val font-tabular">{p.work_count || 0}</div>
                        </div>
                        <div>
                          <div className="mobile-card-metric-label">Total Fees</div>
                          <div className="mobile-card-metric-val font-tabular">{formatINR(p.total_agreed || 0)}</div>
                        </div>
                        <div>
                          <div className="mobile-card-metric-label">Pending Udhar</div>
                          <div className="mobile-card-metric-val font-tabular" style={{ color: pending > 0 ? 'var(--expense-text)' : 'var(--revenue-text)' }}>
                            {formatINR(pending)}
                          </div>
                        </div>
                      </div>
                    </div>
                    <div className="mobile-card-actions">
                      <Button variant="secondary" size="sm" icon={<BookOpen size={14} />} onClick={() => openKhataLedger(p)}>
                        Ledger
                      </Button>
                      {cleanPhone.length >= 10 && pending > 0 && (
                        <a
                          href={`https://wa.me/91${cleanPhone}?text=${encodeURIComponent(
                            `Hello ${p.name}, your pending balance at Gram Panchayat e-Gram Center is ${formatINR(pending)}. Please arrange for settlement.`
                          )}`}
                          target="_blank"
                          rel="noreferrer"
                          className="btn-whatsapp-civic"
                        >
                          <MessageSquare size={14} />
                          <span>WhatsApp</span>
                        </a>
                      )}
                      <Button variant="secondary" size="sm" icon={<Pencil size={14} />} onClick={() => openEditModal(p)}>
                        Edit
                      </Button>
                    </div>
                  </div>
                );
              })
            )}
          </div>

          <Pagination page={page} pageSize={PAGE_SIZE} totalItems={citizens.length} onPageChange={setPage} />
        </div>
      )}

      {/* Add / Edit Citizen Modal */}
      <Modal
        isOpen={isAddModalOpen}
        onClose={() => setIsAddModalOpen(false)}
        title={editingCitizen ? 'Edit Citizen Record' : 'Register Citizen'}
        size="md"
        footer={
          <>
            <Button variant="secondary" onClick={() => setIsAddModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" form="citizen-form" variant="primary" loading={saveMutation.isPending}>
              Save Citizen
            </Button>
          </>
        }
      >
        <form
          id="citizen-form"
          onSubmit={(e) => {
            e.preventDefault();
            saveMutation.mutate();
          }}
        >
          <div className="form-group">
            <label className="form-label" htmlFor="cit-name">
              Full Name *
            </label>
            <input
              id="cit-name"
              type="text"
              className="form-control"
              placeholder="Citizen name in Gujarati or English"
              value={formData.name}
              onChange={(e) => setFormData({ ...formData, name: e.target.value })}
              required
            />
          </div>

          <div className="form-row">
            <div className="form-group">
              <label className="form-label" htmlFor="cit-phone">
                Mobile Number
              </label>
              <input
                id="cit-phone"
                type="tel"
                className="form-control font-tabular"
                placeholder="10-digit mobile"
                value={formData.phone}
                onChange={(e) => setFormData({ ...formData, phone: e.target.value })}
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="cit-type">
                Category
              </label>
              <select
                id="cit-type"
                className="form-select"
                value={formData.citizen_type}
                onChange={(e) => setFormData({ ...formData, citizen_type: e.target.value })}
              >
                <option value="Farmer">Farmer (ખેડૂત)</option>
                <option value="Pensioner">Pensioner (પેન્શનર)</option>
                <option value="Student">Student (વિદ્યાર્થી)</option>
                <option value="General">General Citizen</option>
              </select>
            </div>
          </div>

          <div className="form-row">
            <div className="form-group">
              <label className="form-label" htmlFor="cit-village">
                Village
              </label>
              <input
                id="cit-village"
                type="text"
                className="form-control"
                value={formData.village}
                onChange={(e) => setFormData({ ...formData, village: e.target.value })}
              />
            </div>
            <div className="form-group">
              <label className="form-label" htmlFor="cit-faliyu">
                Faliyu / Ward
              </label>
              <input
                id="cit-faliyu"
                type="text"
                className="form-control"
                value={formData.faliyu}
                onChange={(e) => setFormData({ ...formData, faliyu: e.target.value })}
              />
            </div>
          </div>

          <div className="form-row">
            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label" htmlFor="cit-khata">
                Land Khata No.
              </label>
              <input
                id="cit-khata"
                type="text"
                className="form-control font-mono"
                placeholder="e.g. 142/B"
                value={formData.khata_no}
                onChange={(e) => setFormData({ ...formData, khata_no: e.target.value })}
              />
            </div>
            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label" htmlFor="cit-ration">
                Ration Card No.
              </label>
              <input
                id="cit-ration"
                type="text"
                className="form-control font-mono"
                placeholder="e.g. 2407..."
                value={formData.ration_card_no}
                onChange={(e) => setFormData({ ...formData, ration_card_no: e.target.value })}
              />
            </div>
          </div>
        </form>
      </Modal>

      {/* Citizen Khata Statement & Settlement Modal */}
      <Modal
        isOpen={isKhataModalOpen && Boolean(selectedCitizen)}
        onClose={() => setIsKhataModalOpen(false)}
        title={`Citizen Khata Ledger — ${selectedCitizen?.name || ''}`}
        size="md"
        footer={
          <>
            <Button variant="secondary" onClick={() => setIsKhataModalOpen(false)}>
              Close
            </Button>
            <Button type="submit" form="khata-settle-form" variant="primary" loading={recordPaymentMutation.isPending}>
              Accept Settlement
            </Button>
          </>
        }
      >
        {selectedCitizen && (
          <>
            <div
              style={{
                display: 'flex',
                justifyContent: 'space-between',
                padding: '14px 16px',
                background: 'var(--bg-elevated)',
                border: '1px solid var(--border-subtle)',
                borderRadius: 'var(--radius-sm)',
                marginBottom: '16px',
              }}
            >
              <div>
                <div style={{ fontSize: 'var(--text-label)', color: 'var(--text-muted)' }}>Village &amp; Category</div>
                <div style={{ fontWeight: 600, color: 'var(--text-primary)', marginTop: '4px' }}>
                  {selectedCitizen.village || 'Pali'} • {selectedCitizen.citizen_type || 'General'}
                </div>
              </div>
              <div style={{ textAlign: 'right' }}>
                <div style={{ fontSize: 'var(--text-label)', color: 'var(--text-muted)' }}>Outstanding Udhar</div>
                <div
                  className="font-tabular"
                  style={{
                    fontSize: '1.25rem',
                    fontWeight: 700,
                    color: (selectedCitizen.total_pending || 0) > 0 ? 'var(--expense-text)' : 'var(--revenue-text)',
                    marginTop: '2px',
                  }}
                >
                  {formatINR(selectedCitizen.total_pending || 0)}
                </div>
              </div>
            </div>

            <form
              id="khata-settle-form"
              onSubmit={(e) => {
                e.preventDefault();
                recordPaymentMutation.mutate();
              }}
            >
              <h4 style={{ margin: '0 0 12px', fontSize: 'var(--text-h3)', color: 'var(--text-primary)' }}>
                Record Payment Settlement (રોકડ જમા)
              </h4>
              <div className="form-row">
                <div className="form-group" style={{ marginBottom: 0 }}>
                  <label className="form-label" htmlFor="khata-pay-amt">
                    Payment Amount (₹) *
                  </label>
                  <input
                    id="khata-pay-amt"
                    type="number"
                    className="form-control font-tabular"
                    value={payAmount}
                    onChange={(e) => setPayAmount(e.target.value)}
                    placeholder="e.g. 50"
                    required
                    min="1"
                  />
                </div>
                <div className="form-group" style={{ marginBottom: 0 }}>
                  <label className="form-label" htmlFor="khata-pay-method">
                    Payment Method
                  </label>
                  <select id="khata-pay-method" className="form-select" value={payMethod} onChange={(e) => setPayMethod(e.target.value)}>
                    <option value="Cash">Cash (રોકડ)</option>
                    <option value="UPI">UPI / QR Code</option>
                    <option value="Bank Transfer">Bank Transfer</option>
                  </select>
                </div>
              </div>
            </form>
          </>
        )}
      </Modal>

      <ConfirmDialog
        isOpen={Boolean(deleteTarget)}
        onClose={() => setDeleteTarget(null)}
        onConfirm={() => deleteTarget && deleteMutation.mutate(deleteTarget.id)}
        title="Delete Citizen Record?"
        message={`Remove ${deleteTarget?.name || ''} from the Citizens Directory?`}
        confirmLabel="Delete Citizen"
        tone="danger"
        loading={deleteMutation.isPending}
      />
    </>
  );
};
export default CitizensPage;
