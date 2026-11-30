import React, { useEffect, useMemo, useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  Search,
  Plus,
  Printer,
  Info,
  Pencil,
  Trash2,
  MapPin,
  Phone,
  X,
} from 'lucide-react';
import { workApi, peopleApi, vceApi, formatINR, formatDate, rupeesToPaise } from '../api/client';
import { WorkItem } from '../types';
import { useToast } from '../context/ToastContext';
import { Skeleton } from '../components/common/Skeleton';
import { Modal } from '../components/common/Modal';
import { ConfirmDialog } from '../components/common/ConfirmDialog';
import { Button } from '../components/common/Button';
import { Badge } from '../components/common/Badge';
import { EmptyState } from '../components/common/EmptyState';
import { ErrorState } from '../components/common/ErrorState';
import { Combobox } from '../components/common/FormControls';
import { Pagination } from '../components/common/Pagination';

const PAGE_SIZE = 25;

export const ApplicationsPage: React.FC = () => {
  const [search, setSearch] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('');
  const [page, setPage] = useState(1);

  const [isAddModalOpen, setIsAddModalOpen] = useState(false);
  const [selectedWork, setSelectedWork] = useState<WorkItem | null>(null);
  const [isTimelineOpen, setIsTimelineOpen] = useState(false);
  const [isEditModalOpen, setIsEditModalOpen] = useState(false);
  const [receiptWork, setReceiptWork] = useState<WorkItem | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<WorkItem | null>(null);

  const [personId, setPersonId] = useState<number | ''>('');
  const [selectedServiceId, setSelectedServiceId] = useState<string>('');
  const [paymentMode, setPaymentMode] = useState<string>('Cash');
  const [notes, setNotes] = useState<string>('');
  const [ackNo, setAckNo] = useState<string>('');

  const [editStatus, setEditStatus] = useState<string>('');
  const [editNotes, setEditNotes] = useState<string>('');
  const [editReceivedPaise, setEditReceivedPaise] = useState<number>(0);

  const toast = useToast();
  const queryClient = useQueryClient();

  const { data: workItems = [], isLoading, isError, error, refetch } = useQuery({
    queryKey: ['work', search, statusFilter, categoryFilter],
    queryFn: () =>
      workApi.getAll({
        query: search || undefined,
        status: statusFilter || undefined,
        category: categoryFilter || undefined,
      }),
    placeholderData: (previousData) => previousData,
  });

  const { data: citizens = [] } = useQuery({
    queryKey: ['citizens'],
    queryFn: () => peopleApi.getAll(),
  });

  const { data: serviceCatalog = [] } = useQuery({
    queryKey: ['services-catalog'],
    queryFn: () => vceApi.getServicesCatalog(),
  });

  const { data: profile } = useQuery({
    queryKey: ['vce-profile'],
    queryFn: () => vceApi.getProfile(),
  });

  useEffect(() => {
    setPage(1);
  }, [search, statusFilter, categoryFilter]);

  const categories = Array.from(new Set(serviceCatalog.map((s) => s.category))).filter(Boolean);
  const currentService = serviceCatalog.find((s) => s.id === selectedServiceId);

  const citizenOptions = useMemo(
    () =>
      citizens.map((c) => ({
        value: c.id,
        label: c.name,
        sublabel: [c.village, c.phone].filter(Boolean).join(' • '),
        keywords: `${c.name} ${c.village || ''} ${c.phone || ''}`,
      })),
    [citizens]
  );

  const serviceOptions = useMemo(
    () =>
      serviceCatalog.map((s) => ({
        value: s.id,
        label: `${s.title} — ${formatINR(s.citizen_fee)}`,
        sublabel: `${s.portal} • ${s.category}`,
        keywords: `${s.title} ${s.portal} ${s.category}`,
      })),
    [serviceCatalog]
  );

  const paginatedItems = useMemo(() => {
    const start = (page - 1) * PAGE_SIZE;
    return workItems.slice(start, start + PAGE_SIZE);
  }, [workItems, page]);

  const createWorkMutation = useMutation({
    mutationFn: async () => {
      if (!personId || !currentService) throw new Error('Please select both a citizen and a service.');
      return workApi.create({
        person_id: Number(personId),
        title: currentService.title,
        category: currentService.category,
        agreed_amount: currentService.citizen_fee,
        received_amount: paymentMode === 'Udhar' ? 0 : currentService.citizen_fee,
        pending_amount: paymentMode === 'Udhar' ? currentService.citizen_fee : 0,
        status: 'New',
        portal_name: currentService.portal,
        portal_cost: currentService.portal_deduction,
        panchayat_share: currentService.panchayat_share,
        vce_commission: currentService.vce_commission,
        payment_mode: paymentMode,
        ack_no: ackNo,
        notes,
      });
    },
    onSuccess: () => {
      toast.success('Application token created successfully.');
      queryClient.invalidateQueries({ queryKey: ['work'] });
      queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      queryClient.invalidateQueries({ queryKey: ['rojmel'] });
      setIsAddModalOpen(false);
      setPersonId('');
      setSelectedServiceId('');
      setNotes('');
      setAckNo('');
    },
    onError: (err: any) => toast.error(err.message || 'Failed to create application'),
  });

  const updateWorkMutation = useMutation({
    mutationFn: async (payload?: { id: number; data: Record<string, any> }) => {
      const targetId = payload?.id ?? selectedWork?.id;
      if (!targetId) throw new Error('No application selected.');
      const data = payload?.data ?? {
        status: editStatus,
        notes: editNotes,
        received_amount: editReceivedPaise,
        pending_amount: Math.max(0, (selectedWork?.agreed_amount || 0) - editReceivedPaise),
      };
      return workApi.update(targetId, data);
    },
    onSuccess: (_res, variables) => {
      const prev = selectedWork;
      queryClient.invalidateQueries({ queryKey: ['work'] });
      queryClient.invalidateQueries({ queryKey: ['dashboard'] });

      if (!variables && prev && prev.status !== editStatus) {
        toast.success(`Application updated to "${editStatus}".`, {
          label: 'Undo',
          onClick: () => {
            updateWorkMutation.mutate({
              id: prev.id,
              data: {
                status: prev.status,
                notes: prev.notes || '',
                received_amount: prev.received_amount || 0,
                pending_amount: Math.max(0, (prev.agreed_amount || 0) - (prev.received_amount || 0)),
              },
            });
          },
        });
      } else {
        toast.success('Application updated successfully.');
      }

      setIsEditModalOpen(false);
      setIsTimelineOpen(false);
    },
    onError: (err: any) => toast.error(err.message || 'Failed to update application'),
  });

  const deleteWorkMutation = useMutation({
    mutationFn: async (id: number) => workApi.delete(id),
    onSuccess: () => {
      toast.success('Application deleted.');
      queryClient.invalidateQueries({ queryKey: ['work'] });
      queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      setDeleteTarget(null);
      setIsTimelineOpen(false);
    },
    onError: (err: any) => toast.error(err.message || 'Failed to delete application'),
  });

  const getStatusTone = (status: string): 'revenue' | 'expense' | 'warning' | 'info' | 'neutral' => {
    if (!status) return 'neutral';
    if (status === 'Completed / Delivered' || status === 'Completed') return 'revenue';
    if (status === 'Ready / Printed') return 'info';
    if (status === 'In Progress') return 'warning';
    if (status.includes('Cancelled') || status.includes('Rejected')) return 'expense';
    return 'neutral';
  };

  const openTimeline = (item: WorkItem) => {
    setSelectedWork(item);
    setIsTimelineOpen(true);
  };

  const openEdit = (item: WorkItem) => {
    setSelectedWork(item);
    setEditStatus(item.status);
    setEditNotes(item.notes || '');
    setEditReceivedPaise(item.received_amount || 0);
    setIsEditModalOpen(true);
  };

  const triggerTokenPrint = () => {
    document.body.classList.add('printing-token-receipt');
    const cleanup = () => {
      document.body.classList.remove('printing-token-receipt');
      window.removeEventListener('afterprint', cleanup);
    };
    window.addEventListener('afterprint', cleanup);
    window.print();
    window.setTimeout(cleanup, 1000);
  };

  const receiptToken = receiptWork ? receiptWork.token_no || receiptWork.token_number || `TK-${receiptWork.id}` : '';
  const receiptFee = receiptWork?.agreed_amount || 0;
  const receiptPaid = receiptWork?.received_amount || 0;
  const receiptPending = Math.max(0, receiptFee - receiptPaid);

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
              id="work-search-input"
              aria-label="Search applications"
              className="form-control"
              placeholder="Search citizen, token (TK-...), village, or service..."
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

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '10px', width: '100%', maxWidth: '460px' }}>
            <select
              id="work-status-filter"
              aria-label="Filter by status"
              className="form-select"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              style={{ flex: 1, minWidth: '140px' }}
            >
              <option value="">All Statuses</option>
              <option value="New">New</option>
              <option value="In Progress">In Progress</option>
              <option value="Pending Approval">Pending Approval</option>
              <option value="Ready / Printed">Ready / Printed</option>
              <option value="Completed / Delivered">Completed / Delivered</option>
              <option value="Cancelled / Rejected">Cancelled / Rejected</option>
            </select>
            <select
              id="work-category-filter"
              aria-label="Filter by service category"
              className="form-select"
              value={categoryFilter}
              onChange={(e) => setCategoryFilter(e.target.value)}
              style={{ flex: 1, minWidth: '140px' }}
            >
              <option value="">All Services</option>
              {categories.map((c) => (
                <option key={c} value={c}>
                  {c}
                </option>
              ))}
            </select>
          </div>
        </div>
      </div>

      {isError && workItems.length === 0 ? (
        <ErrorState
          title="Could not load applications"
          message={(error as Error)?.message || 'Check your server connection and retry.'}
          onRetry={() => refetch()}
        />
      ) : (
        <div className="card">
          <div className="card-header">
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <h2 className="card-title">Applications Ledger</h2>
              <Badge id-tag="work-count-badge" tone="neutral" shape="tag" className="font-tabular">
                <span id="work-count-badge">{workItems.length} Applications</span>
              </Badge>
            </div>
            <Button
              variant="primary"
              size="sm"
              icon={<Plus size={14} strokeWidth={2.25} />}
              onClick={() => setIsAddModalOpen(true)}
            >
              New Application
            </Button>
          </div>

          <div className="table-container hide-on-mobile">
            <table className="data-table">
              <thead>
                <tr>
                  <th scope="col" style={{ width: '140px' }}>Token No.</th>
                  <th scope="col" style={{ minWidth: '170px' }}>Citizen &amp; Village</th>
                  <th scope="col" style={{ minWidth: '210px' }}>Service &amp; Portal</th>
                  <th scope="col" style={{ width: '130px' }}>Status</th>
                  <th scope="col" style={{ width: '110px' }}>Date</th>
                  <th scope="col" style={{ width: '95px', textAlign: 'right' }}>Total Fee</th>
                  <th scope="col" style={{ width: '95px', textAlign: 'right' }}>Received</th>
                  <th scope="col" style={{ width: '115px', textAlign: 'right' }}>Pending</th>
                  <th scope="col" style={{ width: '190px', textAlign: 'right' }}>Actions</th>
                </tr>
              </thead>
              <tbody id="work-table-body">
                {isLoading && workItems.length === 0 ? (
                  Array.from({ length: 6 }).map((_, rIdx) => (
                    <tr key={rIdx} className="skeleton-row" aria-hidden="true">
                      <td><Skeleton width="90px" height="22px" variant="rounded" /></td>
                      <td>
                        <div style={{ display: 'flex', flexDirection: 'column', gap: '5px' }}>
                          <Skeleton width="130px" height="14px" variant="text" />
                          <Skeleton width="80px" height="11px" variant="text" />
                        </div>
                      </td>
                      <td>
                        <div style={{ display: 'flex', flexDirection: 'column', gap: '5px' }}>
                          <Skeleton width="160px" height="14px" variant="text" />
                          <Skeleton width="90px" height="11px" variant="text" />
                        </div>
                      </td>
                      <td><Skeleton width="85px" height="22px" variant="rounded" /></td>
                      <td><Skeleton width="75px" height="13px" variant="text" /></td>
                      <td><Skeleton width="60px" height="14px" variant="text" style={{ marginLeft: 'auto' }} /></td>
                      <td><Skeleton width="60px" height="14px" variant="text" style={{ marginLeft: 'auto' }} /></td>
                      <td><Skeleton width="60px" height="14px" variant="text" style={{ marginLeft: 'auto' }} /></td>
                      <td><Skeleton width="120px" height="28px" variant="rounded" style={{ marginLeft: 'auto' }} /></td>
                    </tr>
                  ))
                ) : paginatedItems.length === 0 ? (
                  <tr>
                    <td colSpan={9} style={{ padding: 0 }}>
                      <EmptyState
                        title="No applications found"
                        gujaratiTitle="અરજીઓ મળી નથી"
                        description="Adjust your search or status filter, or create a new citizen service token."
                        actionText={search || statusFilter || categoryFilter ? 'Clear filters' : 'New Application'}
                        onAction={() => {
                          if (search || statusFilter || categoryFilter) {
                            setSearch('');
                            setStatusFilter('');
                            setCategoryFilter('');
                          } else {
                            setIsAddModalOpen(true);
                          }
                        }}
                      />
                    </td>
                  </tr>
                ) : (
                  paginatedItems.map((w) => {
                    const token = w.token_no || w.token_number || `TK-${w.id}`;
                    const pending = Math.max(0, (w.agreed_amount || 0) - (w.received_amount || 0));

                    return (
                      <tr key={w.id} data-work-id={w.id}>
                        <td style={{ whiteSpace: 'nowrap' }}>
                          <span className="token-pill">{token}</span>
                          {w.ack_no && <div className="token-sub font-mono">Ack: {w.ack_no}</div>}
                        </td>
                        <td>
                          <div className="citizen-cell">
                            <div className="citizen-name">{w.person_name || 'Citizen'}</div>
                            <div className="citizen-meta">
                              {w.person_village && (
                                <span className="citizen-meta-item">
                                  <MapPin size={11} />
                                  {w.person_village}
                                </span>
                              )}
                              {w.person_phone && (
                                <span className="citizen-meta-item font-tabular">
                                  <Phone size={11} />
                                  {w.person_phone}
                                </span>
                              )}
                            </div>
                          </div>
                        </td>
                        <td>
                          <div className="service-cell">
                            <div className="service-title">{w.title}</div>
                            <div className="service-meta">
                              <span>{w.service_category || w.category || ''}</span>
                              {w.portal_name && (
                                <Badge tone="warning" shape="tag" style={{ fontSize: '11px', padding: '1px 6px' }}>
                                  {w.portal_name}
                                </Badge>
                              )}
                            </div>
                          </div>
                        </td>
                        <td style={{ whiteSpace: 'nowrap' }}>
                          <Badge tone={getStatusTone(w.status)} dot>
                            {w.status}
                          </Badge>
                        </td>
                        <td className="font-tabular" style={{ whiteSpace: 'nowrap', fontSize: 'var(--text-small)', color: 'var(--text-secondary)' }}>
                          {formatDate(w.start_date || w.created_at)}
                        </td>
                        <td className="font-tabular" style={{ textAlign: 'right', fontWeight: 600 }}>
                          {formatINR(w.agreed_amount)}
                        </td>
                        <td
                          className="font-tabular"
                          style={{
                            textAlign: 'right',
                            fontWeight: 600,
                            color: (w.received_amount || 0) > 0 ? 'var(--revenue-text)' : 'var(--text-muted)',
                          }}
                        >
                          {formatINR(w.received_amount)}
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
                              icon={<Printer size={13} />}
                              onClick={() => setReceiptWork(w)}
                              title="View / Print Token Receipt"
                            >
                              Receipt
                            </Button>
                            <Button
                              variant="secondary"
                              size="sm"
                              icon={<Info size={13} />}
                              onClick={() => openTimeline(w)}
                              title="Application Details"
                            >
                              Details
                            </Button>
                            <Button
                              variant="ghost"
                              size="icon"
                              icon={<Pencil size={14} />}
                              onClick={() => openEdit(w)}
                              title="Edit Application"
                              aria-label={`Edit ${token}`}
                            />
                            <Button
                              variant="ghost"
                              size="icon"
                              icon={<Trash2 size={14} style={{ color: 'var(--expense-text)' }} />}
                              onClick={() => setDeleteTarget(w)}
                              title="Delete Application"
                              aria-label={`Delete ${token}`}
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

          <div className="mobile-card-list show-on-mobile-only" id="mobile-work-list" style={{ padding: '12px' }}>
            {isLoading && workItems.length === 0 ? (
              Array.from({ length: 4 }).map((_, i) => (
                <div className="mobile-card" key={i} style={{ minHeight: '115px' }} aria-hidden="true">
                  <div className="mobile-card-header" style={{ marginBottom: '8px' }}>
                    <Skeleton width="85px" height="20px" variant="rounded" />
                    <Skeleton width="75px" height="20px" variant="rounded" />
                  </div>
                  <Skeleton width="70%" height="16px" variant="text" style={{ marginBottom: '6px' }} />
                  <Skeleton width="45%" height="13px" variant="text" />
                </div>
              ))
            ) : paginatedItems.length === 0 ? (
              <EmptyState
                title="No applications found"
                description="Tap New Application to create a service token."
                actionText="New Application"
                onAction={() => setIsAddModalOpen(true)}
              />
            ) : (
              paginatedItems.map((w) => {
                const token = w.token_no || w.token_number || `TK-${w.id}`;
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
                    <div className="mobile-card-actions">
                      <Button variant="secondary" size="sm" icon={<Printer size={14} />} onClick={() => setReceiptWork(w)}>
                        Receipt
                      </Button>
                      <Button variant="secondary" size="sm" icon={<Info size={14} />} onClick={() => openTimeline(w)}>
                        Details
                      </Button>
                    </div>
                  </div>
                );
              })
            )}
          </div>

          <Pagination page={page} pageSize={PAGE_SIZE} totalItems={workItems.length} onPageChange={setPage} />
        </div>
      )}

      {/* New Application Modal */}
      <Modal
        isOpen={isAddModalOpen}
        onClose={() => setIsAddModalOpen(false)}
        title="New Service Application (નવી અરજી)"
        size="md"
        footer={
          <>
            <Button variant="secondary" onClick={() => setIsAddModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" form="new-work-form" variant="primary" loading={createWorkMutation.isPending}>
              Create Application Token
            </Button>
          </>
        }
      >
        <form
          id="new-work-form"
          onSubmit={(e) => {
            e.preventDefault();
            createWorkMutation.mutate();
          }}
        >
          <Combobox
            label="Citizen / Beneficiary"
            gujaratiLabel="નાગરિક"
            placeholder="Search citizen by name, village, or phone..."
            options={citizenOptions}
            value={personId}
            onChange={(val) => setPersonId(val === '' ? '' : Number(val))}
            required
          />

          <Combobox
            label="Select Service"
            gujaratiLabel="સેવા પસંદ કરો"
            placeholder="Search official Gujarat service catalog..."
            options={serviceOptions}
            value={selectedServiceId}
            onChange={(val) => setSelectedServiceId(String(val))}
            required
          />

          {currentService && (
            <div
              style={{
                padding: '12px 14px',
                background: 'var(--bg-elevated)',
                border: '1px solid var(--border-subtle)',
                borderRadius: 'var(--radius-sm)',
                marginBottom: '14px',
                fontSize: 'var(--text-small)',
              }}
            >
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '4px' }}>
                <span style={{ color: 'var(--text-muted)' }}>Citizen Service Fee:</span>
                <strong className="font-tabular" style={{ color: 'var(--accent-text)' }}>
                  {formatINR(currentService.citizen_fee)}
                </strong>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: '4px' }}>
                <span style={{ color: 'var(--text-muted)' }}>Portal Deduction:</span>
                <span className="font-tabular">{formatINR(currentService.portal_deduction)}</span>
              </div>
              <div style={{ display: 'flex', justifyContent: 'space-between' }}>
                <span style={{ color: 'var(--text-muted)' }}>Panchayat Share / VCE Commission:</span>
                <span className="font-tabular" style={{ color: 'var(--revenue-text)' }}>
                  {formatINR(currentService.panchayat_share)} / {formatINR(currentService.vce_commission)}
                </span>
              </div>
            </div>
          )}

          <div className="form-group">
            <label className="form-label" htmlFor="work-payment-mode">
              Fee Collection Mode
            </label>
            <select id="work-payment-mode" className="form-select" value={paymentMode} onChange={(e) => setPaymentMode(e.target.value)}>
              <option value="Cash">Cash (રોકડ - In Hand)</option>
              <option value="UPI">UPI (Google Pay / PhonePe)</option>
              <option value="Udhar">Udhar (બાકી - Add to Citizen Khata)</option>
            </select>
          </div>

          <div className="form-group">
            <label className="form-label" htmlFor="work-ack-no">
              Application / Acknowledgement No. (optional)
            </label>
            <input
              id="work-ack-no"
              type="text"
              className="form-control font-mono"
              placeholder="e.g. GJ-REV-2026-99214"
              value={ackNo}
              onChange={(e) => setAckNo(e.target.value)}
            />
          </div>

          <div className="form-group" style={{ marginBottom: 0 }}>
            <label className="form-label" htmlFor="work-notes">
              Operational Notes
            </label>
            <textarea
              id="work-notes"
              className="form-control"
              rows={2}
              placeholder="Notes or citizen instructions..."
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
          </div>
        </form>
      </Modal>

      {/* Details & Timeline Modal */}
      <Modal
        isOpen={isTimelineOpen && Boolean(selectedWork)}
        onClose={() => setIsTimelineOpen(false)}
        title="Application Details & History"
        size="lg"
        footer={
          selectedWork && (
            <div style={{ display: 'flex', width: '100%', justifyContent: 'space-between', flexWrap: 'wrap', gap: '8px' }}>
              <Button
                variant="secondary"
                icon={<Printer size={14} />}
                onClick={() => {
                  setIsTimelineOpen(false);
                  setReceiptWork(selectedWork);
                }}
              >
                Token Receipt
              </Button>
              <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
                <Button variant="secondary" icon={<Pencil size={14} />} onClick={() => openEdit(selectedWork)}>
                  Edit
                </Button>
                <Button variant="danger" icon={<Trash2 size={14} />} onClick={() => setDeleteTarget(selectedWork)}>
                  Delete
                </Button>
                <Button variant="secondary" onClick={() => setIsTimelineOpen(false)}>
                  Close
                </Button>
              </div>
            </div>
          )
        }
      >
        {selectedWork && (
          <>
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', gap: '12px', marginBottom: '16px' }}>
              <div>
                <span className="token-pill">
                  {selectedWork.token_no || selectedWork.token_number || `TK-${selectedWork.id}`}
                </span>
                <h3 style={{ margin: '8px 0 4px', fontSize: 'var(--text-h2)', fontWeight: 600, color: 'var(--text-primary)' }}>
                  {selectedWork.title}
                </h3>
                <div style={{ fontSize: 'var(--text-small)', color: 'var(--text-muted)' }}>
                  Citizen: <strong style={{ color: 'var(--text-primary)' }}>{selectedWork.person_name || 'Citizen'}</strong>
                  {selectedWork.person_phone && <span className="font-tabular"> ({selectedWork.person_phone})</span>}
                </div>
              </div>
              <Badge tone={getStatusTone(selectedWork.status)} dot>
                {selectedWork.status}
              </Badge>
            </div>

            <div
              style={{
                display: 'grid',
                gridTemplateColumns: 'repeat(3, 1fr)',
                gap: '12px',
                padding: '14px',
                background: 'var(--bg-elevated)',
                border: '1px solid var(--border-subtle)',
                borderRadius: 'var(--radius-sm)',
                marginBottom: '14px',
                textAlign: 'center',
              }}
            >
              <div>
                <div style={{ fontSize: 'var(--text-label)', color: 'var(--text-muted)' }}>Total Fee</div>
                <div className="font-tabular" style={{ fontSize: '1.1rem', fontWeight: 700, color: 'var(--text-primary)', marginTop: '4px' }}>
                  {formatINR(selectedWork.agreed_amount)}
                </div>
              </div>
              <div>
                <div style={{ fontSize: 'var(--text-label)', color: 'var(--text-muted)' }}>Received</div>
                <div className="font-tabular" style={{ fontSize: '1.1rem', fontWeight: 700, color: 'var(--revenue-text)', marginTop: '4px' }}>
                  {formatINR(selectedWork.received_amount)}
                </div>
              </div>
              <div>
                <div style={{ fontSize: 'var(--text-label)', color: 'var(--text-muted)' }}>Pending (Udhar)</div>
                <div
                  className="font-tabular"
                  style={{
                    fontSize: '1.1rem',
                    fontWeight: 700,
                    color:
                      Math.max(0, (selectedWork.agreed_amount || 0) - (selectedWork.received_amount || 0)) > 0
                        ? 'var(--expense-text)'
                        : 'var(--revenue-text)',
                    marginTop: '4px',
                  }}
                >
                  {formatINR(Math.max(0, (selectedWork.agreed_amount || 0) - (selectedWork.received_amount || 0)))}
                </div>
              </div>
            </div>

            {selectedWork.notes && (
              <div style={{ fontSize: 'var(--text-small)', color: 'var(--text-secondary)' }}>
                <strong>Notes:</strong> {selectedWork.notes}
              </div>
            )}
          </>
        )}
      </Modal>

      {/* Edit Application Modal */}
      <Modal
        isOpen={isEditModalOpen && Boolean(selectedWork)}
        onClose={() => setIsEditModalOpen(false)}
        title="Edit Application Status & Payment"
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setIsEditModalOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" form="edit-work-form" variant="primary" loading={updateWorkMutation.isPending}>
              Save Changes
            </Button>
          </>
        }
      >
        {selectedWork && (
          <form
            id="edit-work-form"
            onSubmit={(e) => {
              e.preventDefault();
              updateWorkMutation.mutate(undefined);
            }}
          >
            <div className="form-group">
              <label className="form-label" htmlFor="edit-work-status">
                Application Status
              </label>
              <select id="edit-work-status" className="form-select" value={editStatus} onChange={(e) => setEditStatus(e.target.value)}>
                <option value="New">New</option>
                <option value="In Progress">In Progress</option>
                <option value="Pending Approval">Pending Approval</option>
                <option value="Ready / Printed">Ready / Printed</option>
                <option value="Completed / Delivered">Completed / Delivered</option>
                <option value="Cancelled / Rejected">Cancelled / Rejected</option>
              </select>
            </div>

            <div className="form-group">
              <label className="form-label" htmlFor="edit-work-received">
                Received Fee Amount (₹)
              </label>
              <input
                id="edit-work-received"
                type="number"
                className="form-control font-tabular"
                value={(editReceivedPaise / 100).toFixed(0)}
                onChange={(e) => setEditReceivedPaise(rupeesToPaise(e.target.value))}
                max={(selectedWork.agreed_amount || 0) / 100}
              />
              <small style={{ color: 'var(--text-muted)', display: 'block', marginTop: '4px' }}>
                Total agreed fee: {formatINR(selectedWork.agreed_amount)}
              </small>
            </div>

            <div className="form-group" style={{ marginBottom: 0 }}>
              <label className="form-label" htmlFor="edit-work-notes">
                Notes
              </label>
              <textarea
                id="edit-work-notes"
                className="form-control"
                rows={3}
                value={editNotes}
                onChange={(e) => setEditNotes(e.target.value)}
              />
            </div>
          </form>
        )}
      </Modal>

      {/* Printable Token Acknowledgment Receipt Modal */}
      <Modal
        isOpen={Boolean(receiptWork)}
        onClose={() => setReceiptWork(null)}
        title="Token Acknowledgment Receipt"
        subtitle={receiptToken}
        size="md"
        footer={
          <>
            <Button variant="secondary" onClick={() => setReceiptWork(null)}>
              Close
            </Button>
            <Button variant="primary" icon={<Printer size={14} />} onClick={triggerTokenPrint}>
              Print Token Slip
            </Button>
          </>
        }
      >
        {receiptWork && (
          <div
            style={{
              padding: '20px',
              background: 'var(--bg-elevated)',
              border: '1px solid var(--border-default)',
              borderRadius: 'var(--radius-md)',
            }}
          >
            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'flex-start', borderBottom: '1px solid var(--border-subtle)', paddingBottom: '12px', marginBottom: '12px' }}>
              <div>
                <div style={{ fontWeight: 700, fontSize: 'var(--text-h3)', color: 'var(--text-primary)' }}>
                  {profile?.gram_panchayat || 'Pali'} e-Gram Vishwagram Center
                </div>
                <div style={{ fontSize: 'var(--text-caption)', color: 'var(--text-muted)' }}>
                  Center ID: {profile?.center_id || 'GJ-1234'} • Taluka: {profile?.taluka || 'Pali'}
                </div>
              </div>
              <div style={{ textAlign: 'right' }}>
                <div className="font-mono" style={{ fontWeight: 700, fontSize: 'var(--text-h3)', color: 'var(--accent-text)' }}>
                  {receiptToken}
                </div>
                <div className="font-tabular" style={{ fontSize: 'var(--text-caption)', color: 'var(--text-muted)' }}>
                  {formatDate(receiptWork.start_date || receiptWork.created_at)}
                </div>
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '10px', fontSize: 'var(--text-small)', marginBottom: '14px' }}>
              <div>
                <span style={{ color: 'var(--text-muted)' }}>Citizen:</span>{' '}
                <strong className="font-gujarati">{receiptWork.person_name || 'Walk-in Citizen'}</strong>
              </div>
              <div>
                <span style={{ color: 'var(--text-muted)' }}>Mobile:</span>{' '}
                <strong className="font-tabular">{receiptWork.person_phone || '—'}</strong>
              </div>
              <div>
                <span style={{ color: 'var(--text-muted)' }}>Service:</span>{' '}
                <strong>{receiptWork.title}</strong>
              </div>
              <div>
                <span style={{ color: 'var(--text-muted)' }}>Portal:</span>{' '}
                <strong>{receiptWork.portal_name || 'General'}</strong>
              </div>
            </div>

            <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '8px', padding: '10px', borderRadius: 'var(--radius-sm)', background: 'var(--bg-surface)', border: '1px solid var(--border-subtle)', textAlign: 'center' }}>
              <div>
                <div style={{ fontSize: 'var(--text-caption)', color: 'var(--text-muted)' }}>Total Fee</div>
                <div className="font-tabular" style={{ fontWeight: 700 }}>{formatINR(receiptFee)}</div>
              </div>
              <div>
                <div style={{ fontSize: 'var(--text-caption)', color: 'var(--text-muted)' }}>Paid</div>
                <div className="font-tabular" style={{ fontWeight: 700, color: 'var(--revenue-text)' }}>{formatINR(receiptPaid)}</div>
              </div>
              <div>
                <div style={{ fontSize: 'var(--text-caption)', color: 'var(--text-muted)' }}>Balance Due</div>
                <div className="font-tabular" style={{ fontWeight: 700, color: receiptPending > 0 ? 'var(--expense-text)' : 'var(--revenue-text)' }}>{formatINR(receiptPending)}</div>
              </div>
            </div>

            <p style={{ margin: '12px 0 0', fontSize: 'var(--text-caption)', color: 'var(--text-muted)', textAlign: 'center' }}>
              Please present this token slip ({receiptToken}) when collecting your digitally signed certificate.
            </p>
          </div>
        )}
      </Modal>

      {/* Isolated Print-Only Token Slip */}
      {receiptWork && (
        <div className="token-receipt-print-only">
          <div style={{ display: 'flex', justifyContent: 'space-between', borderBottom: '1px solid #0f172a', paddingBottom: '8px', marginBottom: '10px' }}>
            <div>
              <div style={{ fontWeight: 800, fontSize: '11pt' }}>{profile?.gram_panchayat || 'Pali'} e-Gram Center</div>
              <div style={{ fontSize: '8pt' }}>e-Gram Vishwagram Project • Center ID: {profile?.center_id || 'GJ-1234'}</div>
            </div>
            <div style={{ textAlign: 'right' }}>
              <div style={{ fontFamily: 'monospace', fontWeight: 800, fontSize: '10.5pt' }}>{receiptToken}</div>
              <div style={{ fontSize: '8pt' }}>Date: {formatDate(receiptWork.start_date || receiptWork.created_at)}</div>
            </div>
          </div>
          <div style={{ fontSize: '9pt', lineHeight: 1.5, marginBottom: '10px' }}>
            <div><strong>Citizen:</strong> {receiptWork.person_name || 'Walk-in Citizen'} {receiptWork.person_phone ? `(${receiptWork.person_phone})` : ''}</div>
            <div><strong>Service:</strong> {receiptWork.title} ({receiptWork.portal_name || 'General'})</div>
            {receiptWork.ack_no && <div><strong>Portal Ack No.:</strong> {receiptWork.ack_no}</div>}
          </div>
          <div style={{ display: 'flex', justifyContent: 'space-between', borderTop: '1px dashed #64748b', borderBottom: '1px dashed #64748b', padding: '6px 0', fontSize: '9pt', fontWeight: 700 }}>
            <span>Fee: {formatINR(receiptFee)}</span>
            <span>Paid: {formatINR(receiptPaid)}</span>
            <span>Pending: {formatINR(receiptPending)}</span>
          </div>
          <div style={{ marginTop: '10px', display: 'flex', justifyContent: 'space-between', fontSize: '7.5pt' }}>
            <span>Keep this receipt for certificate collection.</span>
            <span>VCE: {profile?.vce_name || 'Operator'}</span>
          </div>
        </div>
      )}

      <ConfirmDialog
        isOpen={Boolean(deleteTarget)}
        onClose={() => setDeleteTarget(null)}
        onConfirm={() => deleteTarget && deleteWorkMutation.mutate(deleteTarget.id)}
        title="Delete Application Token?"
        message={`This will permanently remove application ${
          deleteTarget ? deleteTarget.token_no || deleteTarget.token_number || `TK-${deleteTarget.id}` : ''
        } (${deleteTarget?.title || ''}) from the ledger.`}
        confirmLabel="Delete Application"
        tone="danger"
        loading={deleteWorkMutation.isPending}
      />
    </>
  );
};
export default ApplicationsPage;
