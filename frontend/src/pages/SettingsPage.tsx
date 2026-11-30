import React, { useState, useEffect } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  Building2,
  Palette,
  Smartphone,
  Sun,
  Moon,
  Wallet,
  Tags,
  Download,
  Plus,
  X,
  SlidersHorizontal,
} from 'lucide-react';
import { vceApi, settingsApi, formatINR, rupeesToPaise } from '../api/client';
import { PanchayatProfile, PortalWallet } from '../types';
import { useToast } from '../context/ToastContext';
import { useTheme } from '../context/ThemeContext';
import { SettingsSkeleton } from '../components/common/PageSkeletons';
import { Modal } from '../components/common/Modal';
import { Button } from '../components/common/Button';
import { Badge } from '../components/common/Badge';
import { EmptyState } from '../components/common/EmptyState';
import { ErrorState } from '../components/common/ErrorState';

export const SettingsPage: React.FC = () => {
  const toast = useToast();
  const queryClient = useQueryClient();
  const { theme, setTheme, density, setDensity } = useTheme();

  const { data: profile, isLoading: isProfileLoading, isError, error, refetch } = useQuery<PanchayatProfile>({
    queryKey: ['vce-profile'],
    queryFn: () => vceApi.getProfile(),
    placeholderData: (previousData) => previousData,
  });

  const { data: wallets = [] } = useQuery<PortalWallet[]>({
    queryKey: ['portal-wallets'],
    queryFn: () => vceApi.getWallets(),
    placeholderData: (previousData) => previousData,
  });

  const { data: workCategories = [] } = useQuery({
    queryKey: ['settings-work-categories'],
    queryFn: () => settingsApi.getWorkCategories(),
  });

  const { data: expenseCategories = [] } = useQuery({
    queryKey: ['settings-expense-categories'],
    queryFn: () => settingsApi.getExpenseCategories(),
  });

  const [profData, setProfData] = useState({
    gram_panchayat: '',
    center_id: '',
    taluka: '',
    district: '',
    vce_name: '',
    vce_phone: '',
    talati_name: '',
  });

  useEffect(() => {
    if (profile) {
      setProfData({
        gram_panchayat: profile.gram_panchayat || '',
        center_id: profile.center_id || '',
        taluka: profile.taluka || '',
        district: profile.district || '',
        vce_name: profile.vce_name || '',
        vce_phone: profile.vce_phone || '',
        talati_name: profile.talati_name || '',
      });
    }
  }, [profile]);

  const [isAddWalletOpen, setIsAddWalletOpen] = useState(false);
  const [newWalletName, setNewWalletName] = useState('');
  const [newWalletBal, setNewWalletBal] = useState('');
  const [newWalletMin, setNewWalletMin] = useState('500');

  const [topupWallet, setTopupWallet] = useState<PortalWallet | null>(null);
  const [topupAmount, setTopupAmount] = useState('');
  const [topupMethod, setTopupMethod] = useState('UPI');
  const [topupRef, setTopupRef] = useState('');

  const [newWCat, setNewWCat] = useState('');
  const [newECat, setNewECat] = useState('');

  const updateProfileMutation = useMutation({
    mutationFn: async () => vceApi.updateProfile(profData),
    onSuccess: () => {
      toast.success('Panchayat Center Profile saved.');
      queryClient.invalidateQueries({ queryKey: ['vce-profile'] });
      queryClient.invalidateQueries({ queryKey: ['dashboard'] });
    },
    onError: (err: any) => toast.error(err.message || 'Failed to update profile'),
  });

  const addWalletMutation = useMutation({
    mutationFn: async () => {
      if (!newWalletName.trim()) throw new Error('Portal name is required.');
      return vceApi.createWallet({
        portal_name: newWalletName.trim(),
        current_balance: rupeesToPaise(newWalletBal || '0'),
        min_alert_balance: rupeesToPaise(newWalletMin || '500'),
      });
    },
    onSuccess: () => {
      toast.success('Portal wallet configured.');
      queryClient.invalidateQueries({ queryKey: ['portal-wallets'] });
      queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      setIsAddWalletOpen(false);
      setNewWalletName('');
      setNewWalletBal('');
    },
    onError: (err: any) => toast.error(err.message || 'Failed to add wallet'),
  });

  const topupMutation = useMutation({
    mutationFn: async () => {
      if (!topupWallet || !topupAmount) throw new Error('Wallet and amount are required.');
      return vceApi.topupWallet(topupWallet.id, {
        amount: rupeesToPaise(topupAmount),
        payment_method: topupMethod,
        reference_no: topupRef,
      });
    },
    onSuccess: () => {
      toast.success('Portal wallet recharged.');
      queryClient.invalidateQueries({ queryKey: ['portal-wallets'] });
      queryClient.invalidateQueries({ queryKey: ['dashboard'] });
      queryClient.invalidateQueries({ queryKey: ['rojmel'] });
      setTopupWallet(null);
      setTopupAmount('');
      setTopupRef('');
    },
    onError: (err: any) => toast.error(err.message || 'Top-up failed'),
  });

  const addWCatMutation = useMutation({
    mutationFn: async () => {
      if (!newWCat.trim()) throw new Error('Category name is required.');
      return settingsApi.createWorkCategory({ name: newWCat.trim() });
    },
    onSuccess: () => {
      toast.success('Service category added.');
      queryClient.invalidateQueries({ queryKey: ['settings-work-categories'] });
      setNewWCat('');
    },
    onError: (err: any) => toast.error(err.message || 'Failed to add category'),
  });

  const deleteWCatMutation = useMutation({
    mutationFn: async (id: number) => settingsApi.deleteWorkCategory(id),
    onSuccess: () => {
      toast.success('Service category removed.');
      queryClient.invalidateQueries({ queryKey: ['settings-work-categories'] });
    },
  });

  const addECatMutation = useMutation({
    mutationFn: async () => {
      if (!newECat.trim()) throw new Error('Expense category name is required.');
      return settingsApi.createExpenseCategory({ name: newECat.trim() });
    },
    onSuccess: () => {
      toast.success('Expense category added.');
      queryClient.invalidateQueries({ queryKey: ['settings-expense-categories'] });
      setNewECat('');
    },
    onError: (err: any) => toast.error(err.message || 'Failed to add expense category'),
  });

  const deleteECatMutation = useMutation({
    mutationFn: async (id: number) => settingsApi.deleteExpenseCategory(id),
    onSuccess: () => {
      toast.success('Expense category removed.');
      queryClient.invalidateQueries({ queryKey: ['settings-expense-categories'] });
    },
  });

  return (
    <>
      {isError && !profile ? (
        <ErrorState
          title="Could not load settings"
          message={(error as Error)?.message || 'Check your server connection and retry.'}
          onRetry={() => refetch()}
        />
      ) : isProfileLoading && !profile ? (
        <SettingsSkeleton />
      ) : (
        <>
          <div className="card" style={{ marginBottom: '20px' }}>
            <div className="card-header">
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <Building2 size={18} style={{ color: 'var(--accent-text)' }} />
                <h2 className="card-title">Gram Panchayat Center Profile (ગ્રામ પંચાયત પ્રોફાઇલ)</h2>
              </div>
            </div>
            <div className="card-body">
              <form
                id="form-panchayat-profile"
                onSubmit={(e) => {
                  e.preventDefault();
                  updateProfileMutation.mutate();
                }}
              >
                <div className="form-row">
                  <div className="form-group">
                    <label className="form-label" htmlFor="input-prof-gp">
                      Gram Panchayat Name *
                    </label>
                    <input
                      type="text"
                      id="input-prof-gp"
                      className="form-control"
                      placeholder="e.g. Pali Gram Panchayat"
                      value={profData.gram_panchayat}
                      onChange={(e) => setProfData({ ...profData, gram_panchayat: e.target.value })}
                      spellCheck={false}
                      required
                    />
                  </div>
                  <div className="form-group">
                    <label className="form-label" htmlFor="input-prof-center-id">
                      e-Gram Center Code / ID *
                    </label>
                    <input
                      type="text"
                      id="input-prof-center-id"
                      className="form-control font-mono"
                      placeholder="e.g. EGRAM-GJ-0142"
                      value={profData.center_id}
                      onChange={(e) => setProfData({ ...profData, center_id: e.target.value })}
                      spellCheck={false}
                      required
                    />
                  </div>
                </div>

                <div className="form-row">
                  <div className="form-group">
                    <label className="form-label" htmlFor="input-prof-taluka">
                      Taluka *
                    </label>
                    <input
                      type="text"
                      id="input-prof-taluka"
                      className="form-control"
                      value={profData.taluka}
                      onChange={(e) => setProfData({ ...profData, taluka: e.target.value })}
                      spellCheck={false}
                      required
                    />
                  </div>
                  <div className="form-group">
                    <label className="form-label" htmlFor="input-prof-district">
                      District *
                    </label>
                    <input
                      type="text"
                      id="input-prof-district"
                      className="form-control"
                      value={profData.district}
                      onChange={(e) => setProfData({ ...profData, district: e.target.value })}
                      spellCheck={false}
                      required
                    />
                  </div>
                </div>

                <div className="form-row">
                  <div className="form-group">
                    <label className="form-label" htmlFor="input-prof-vce-name">
                      VCE Full Name *
                    </label>
                    <input
                      type="text"
                      id="input-prof-vce-name"
                      className="form-control"
                      value={profData.vce_name}
                      onChange={(e) => setProfData({ ...profData, vce_name: e.target.value })}
                      spellCheck={false}
                      required
                    />
                  </div>
                  <div className="form-group">
                    <label className="form-label" htmlFor="input-prof-vce-phone">
                      VCE Mobile Number *
                    </label>
                    <input
                      type="tel"
                      id="input-prof-vce-phone"
                      className="form-control font-tabular"
                      value={profData.vce_phone}
                      onChange={(e) => setProfData({ ...profData, vce_phone: e.target.value })}
                      spellCheck={false}
                      required
                    />
                  </div>
                  <div className="form-group">
                    <label className="form-label" htmlFor="input-prof-talati">
                      Talati-cum-Mantri Name
                    </label>
                    <input
                      type="text"
                      id="input-prof-talati"
                      className="form-control"
                      value={profData.talati_name}
                      onChange={(e) => setProfData({ ...profData, talati_name: e.target.value })}
                      spellCheck={false}
                    />
                  </div>
                </div>

                <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: '8px' }}>
                  <Button type="submit" variant="primary" loading={updateProfileMutation.isPending}>
                    Save Center Profile
                  </Button>
                </div>
              </form>
            </div>
          </div>

          {/* Display & Theme + Table Density Preferences */}
          <div className="card" style={{ marginBottom: '20px' }}>
            <div className="card-header">
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <Palette size={18} style={{ color: 'var(--accent-text)' }} />
                <h2 className="card-title">Display &amp; Theme Preferences</h2>
              </div>
            </div>
            <div className="card-body">
              <p style={{ color: 'var(--text-muted)', fontSize: 'var(--text-small)', marginBottom: '14px', maxWidth: '65ch' }}>
                Choose light or dark mode and table density for your VCE workspace. Both themes meet WCAG 2.2 AA contrast.
              </p>

              <div style={{ display: 'flex', flexWrap: 'wrap', gap: '12px', marginBottom: '18px' }}>
                <label
                  className="theme-choice-card"
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: '12px',
                    padding: '14px 18px',
                    border: `2px solid ${theme === 'light' ? 'var(--accent-solid)' : 'var(--border-default)'}`,
                    borderRadius: 'var(--radius-md)',
                    cursor: 'pointer',
                    background: 'var(--bg-elevated)',
                    minWidth: '230px',
                  }}
                >
                  <input
                    type="radio"
                    name="vce-theme-radio"
                    value="light"
                    checked={theme === 'light'}
                    onChange={() => setTheme('light')}
                  />
                  <Sun size={18} style={{ color: 'var(--warning-text)', flexShrink: 0 }} />
                  <div>
                    <div style={{ fontWeight: 600, fontSize: 'var(--text-body)', color: 'var(--text-primary)' }}>
                      Daytime Light Mode
                    </div>
                    <div style={{ fontSize: 'var(--text-caption)', color: 'var(--text-muted)' }}>
                      Optimized for daylight clarity in Gram Panchayat
                    </div>
                  </div>
                </label>

                <label
                  className="theme-choice-card"
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: '12px',
                    padding: '14px 18px',
                    border: `2px solid ${theme === 'dark' ? 'var(--accent-solid)' : 'var(--border-default)'}`,
                    borderRadius: 'var(--radius-md)',
                    cursor: 'pointer',
                    background: 'var(--bg-elevated)',
                    minWidth: '230px',
                  }}
                >
                  <input
                    type="radio"
                    name="vce-theme-radio"
                    value="dark"
                    checked={theme === 'dark'}
                    onChange={() => setTheme('dark')}
                  />
                  <Moon size={18} style={{ color: 'var(--accent-text)', flexShrink: 0 }} />
                  <div>
                    <div style={{ fontWeight: 600, fontSize: 'var(--text-body)', color: 'var(--text-primary)' }}>
                      Modern Dark Mode
                    </div>
                    <div style={{ fontSize: 'var(--text-caption)', color: 'var(--text-muted)' }}>
                      Comfortable for extended evening ledger tallies
                    </div>
                  </div>
                </label>
              </div>

              <div style={{ borderTop: '1px solid var(--border-subtle)', paddingTop: '14px', display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: '12px' }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <SlidersHorizontal size={16} style={{ color: 'var(--text-muted)' }} />
                  <div>
                    <div style={{ fontSize: 'var(--text-small)', fontWeight: 600, color: 'var(--text-primary)' }}>Ledger Table Density</div>
                    <div style={{ fontSize: 'var(--text-caption)', color: 'var(--text-muted)' }}>
                      Compact mode fits more rows on screen during Rojmel and Audit review.
                    </div>
                  </div>
                </div>
                <div style={{ display: 'flex', gap: '8px' }}>
                  <Button variant={density === 'comfortable' ? 'primary' : 'secondary'} size="sm" onClick={() => setDensity('comfortable')}>
                    Comfortable
                  </Button>
                  <Button variant={density === 'compact' ? 'primary' : 'secondary'} size="sm" onClick={() => setDensity('compact')}>
                    Compact
                  </Button>
                </div>
              </div>
            </div>
          </div>

          <div className="card apk-download-option" id="card-apk-distribution" style={{ marginBottom: '20px' }}>
            <div className="card-header">
              <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                <Smartphone size={18} style={{ color: 'var(--accent-text)' }} />
                <h2 className="card-title">Android Mobile App &amp; APK Distribution (મોબાઇલ એપ્લિકેશન)</h2>
              </div>
              <Badge tone="revenue" shape="tag">
                Latest v2.0.0
              </Badge>
            </div>
            <div className="card-body">
              <div style={{ display: 'flex', flexWrap: 'wrap', alignItems: 'center', justifyContent: 'space-between', gap: '16px' }}>
                <div style={{ flex: 1, minWidth: '260px' }}>
                  <h3 style={{ fontSize: 'var(--text-h2)', fontWeight: 600, margin: '0 0 4px', color: 'var(--text-primary)' }}>
                    VCE Pali — e-Gram Official Companion
                  </h3>
                  <p style={{ fontSize: 'var(--text-small)', color: 'var(--text-muted)', margin: '0 0 10px', lineHeight: 1.5, maxWidth: '65ch' }}>
                    Dedicated Android workstation app connecting directly to this cloud server. Features AI Smart Copilot (Camera, PDF &amp; Gujarati Voice), Rojmel Daybook, Citizen directory, WhatsApp payment reminders, native printing, and CSV exports.
                  </p>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '12px', fontSize: 'var(--text-caption)', color: 'var(--text-secondary)' }}>
                    <span>
                      <strong>Package:</strong> <code className="font-mono">com.vcegujarat.app</code>
                    </span>
                    <span>•</span>
                    <span>
                      <strong>APK Size:</strong> 14.53 MB
                    </span>
                    <span>•</span>
                    <span>
                      <strong>Route:</strong>{' '}
                      <a href="/download/apk" style={{ color: 'var(--accent-text)', textDecoration: 'underline' }}>
                        /download/apk
                      </a>
                    </span>
                  </div>
                </div>
                <a href="/download/apk" download="VCE_Pali.apk" className="btn btn-primary">
                  <Download size={16} />
                  <span>Download Latest APK</span>
                </a>
              </div>
            </div>
          </div>

          <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', gap: '20px' }}>
            {/* Portal Wallets */}
            <div className="card">
              <div className="card-header">
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <Wallet size={17} style={{ color: 'var(--accent-text)' }} />
                  <h2 className="card-title">Portal Wallets &amp; Floats</h2>
                </div>
                <Button variant="secondary" size="sm" icon={<Plus size={14} />} onClick={() => setIsAddWalletOpen(true)}>
                  Add Portal
                </Button>
              </div>
              <div className="card-body">
                {wallets.length === 0 ? (
                  <EmptyState title="No portal wallets configured" description="Add AnyRoR, Digital Gujarat, or CSC deposit floats." />
                ) : (
                  <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
                    {wallets.map((w) => (
                      <div
                        key={w.id}
                        style={{
                          display: 'flex',
                          justifyContent: 'space-between',
                          alignItems: 'center',
                          padding: '10px 0',
                          borderBottom: '1px solid var(--border-subtle)',
                        }}
                      >
                        <div>
                          <div style={{ fontWeight: 600, fontSize: 'var(--text-small)', color: 'var(--text-primary)' }}>{w.portal_name}</div>
                          <div className="font-tabular" style={{ fontSize: 'var(--text-caption)', color: 'var(--text-muted)' }}>
                            Min Alert: {formatINR(w.min_alert_balance || w.low_balance_threshold)}
                          </div>
                        </div>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                          <span
                            className="font-tabular"
                            style={{ fontWeight: 700, color: w.is_low_balance ? 'var(--expense-text)' : 'var(--revenue-text)' }}
                          >
                            {formatINR(w.current_balance || w.balance)}
                          </span>
                          <Button variant="secondary" size="sm" onClick={() => setTopupWallet(w)}>
                            Top-up
                          </Button>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>

            {/* Work Categories */}
            <div className="card">
              <div className="card-header">
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <Tags size={17} style={{ color: 'var(--accent-text)' }} />
                  <h2 className="card-title">Work &amp; Service Categories</h2>
                </div>
              </div>
              <div className="card-body">
                <div style={{ display: 'flex', gap: '8px', marginBottom: '14px' }}>
                  <input
                    type="text"
                    aria-label="New service category"
                    className="form-control"
                    placeholder="New service category..."
                    value={newWCat}
                    onChange={(e) => setNewWCat(e.target.value)}
                  />
                  <Button variant="primary" onClick={() => addWCatMutation.mutate()} loading={addWCatMutation.isPending}>
                    Add
                  </Button>
                </div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
                  {workCategories.map((c: any) => (
                    <Badge key={c.id} tone="neutral" shape="tag">
                      <span>{c.name}</span>
                      <button
                        type="button"
                        aria-label={`Remove ${c.name}`}
                        onClick={() => deleteWCatMutation.mutate(c.id)}
                        style={{ background: 'none', border: 'none', color: 'var(--text-muted)', cursor: 'pointer', display: 'inline-flex', padding: 0 }}
                      >
                        <X size={12} />
                      </button>
                    </Badge>
                  ))}
                </div>
              </div>
            </div>

            {/* Expense Categories CRUD */}
            <div className="card">
              <div className="card-header">
                <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
                  <Tags size={17} style={{ color: 'var(--expense-text)' }} />
                  <h2 className="card-title">Center Expense Categories</h2>
                </div>
              </div>
              <div className="card-body">
                <div style={{ display: 'flex', gap: '8px', marginBottom: '14px' }}>
                  <input
                    type="text"
                    aria-label="New expense category"
                    className="form-control"
                    placeholder="New expense category..."
                    value={newECat}
                    onChange={(e) => setNewECat(e.target.value)}
                  />
                  <Button variant="primary" onClick={() => addECatMutation.mutate()} loading={addECatMutation.isPending}>
                    Add
                  </Button>
                </div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px' }}>
                  {expenseCategories.map((c: any) => (
                    <Badge key={c.id} tone="expense" shape="tag">
                      <span>{c.name}</span>
                      <button
                        type="button"
                        aria-label={`Remove ${c.name}`}
                        onClick={() => deleteECatMutation.mutate(c.id)}
                        style={{ background: 'none', border: 'none', color: 'inherit', cursor: 'pointer', display: 'inline-flex', padding: 0 }}
                      >
                        <X size={12} />
                      </button>
                    </Badge>
                  ))}
                </div>
              </div>
            </div>
          </div>
        </>
      )}

      <Modal
        isOpen={isAddWalletOpen}
        onClose={() => setIsAddWalletOpen(false)}
        title="Configure Portal Wallet Float"
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setIsAddWalletOpen(false)}>
              Cancel
            </Button>
            <Button type="submit" form="add-wallet-form" variant="primary" loading={addWalletMutation.isPending}>
              Add Portal
            </Button>
          </>
        }
      >
        <form
          id="add-wallet-form"
          onSubmit={(e) => {
            e.preventDefault();
            addWalletMutation.mutate();
          }}
        >
          <div className="form-group">
            <label className="form-label" htmlFor="new-wallet-name">
              Portal Name *
            </label>
            <input
              id="new-wallet-name"
              type="text"
              className="form-control"
              placeholder="e.g. AnyRoR 7/12, Digital Gujarat, CSC"
              value={newWalletName}
              onChange={(e) => setNewWalletName(e.target.value)}
              required
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="new-wallet-bal">
              Current Balance (₹)
            </label>
            <input
              id="new-wallet-bal"
              type="number"
              className="form-control font-tabular"
              placeholder="e.g. 1500"
              value={newWalletBal}
              onChange={(e) => setNewWalletBal(e.target.value)}
            />
          </div>
          <div className="form-group" style={{ marginBottom: 0 }}>
            <label className="form-label" htmlFor="new-wallet-min">
              Low Balance Alert Threshold (₹)
            </label>
            <input
              id="new-wallet-min"
              type="number"
              className="form-control font-tabular"
              value={newWalletMin}
              onChange={(e) => setNewWalletMin(e.target.value)}
            />
          </div>
        </form>
      </Modal>

      <Modal
        isOpen={Boolean(topupWallet)}
        onClose={() => setTopupWallet(null)}
        title={`Top-up ${topupWallet?.portal_name || ''}`}
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setTopupWallet(null)}>
              Cancel
            </Button>
            <Button type="submit" form="settings-topup-form" variant="primary" loading={topupMutation.isPending}>
              Confirm Top-up
            </Button>
          </>
        }
      >
        <form
          id="settings-topup-form"
          onSubmit={(e) => {
            e.preventDefault();
            topupMutation.mutate();
          }}
        >
          <div className="form-group">
            <label className="form-label" htmlFor="set-topup-amt">
              Recharge Amount (₹) *
            </label>
            <input
              id="set-topup-amt"
              type="number"
              className="form-control font-tabular"
              placeholder="e.g. 500"
              value={topupAmount}
              onChange={(e) => setTopupAmount(e.target.value)}
              required
              min="1"
            />
          </div>
          <div className="form-group">
            <label className="form-label" htmlFor="set-topup-method">
              Payment Method
            </label>
            <select id="set-topup-method" className="form-select" value={topupMethod} onChange={(e) => setTopupMethod(e.target.value)}>
              <option value="UPI">UPI / PhonePe / GPay</option>
              <option value="Bank Transfer">Bank Transfer / NetBanking</option>
              <option value="Debit Card">Debit Card</option>
            </select>
          </div>
          <div className="form-group" style={{ marginBottom: 0 }}>
            <label className="form-label" htmlFor="set-topup-ref">
              Bank Reference / UTR No.
            </label>
            <input
              id="set-topup-ref"
              type="text"
              className="form-control font-mono"
              placeholder="e.g. UPI Ref No."
              value={topupRef}
              onChange={(e) => setTopupRef(e.target.value)}
            />
          </div>
        </form>
      </Modal>
    </>
  );
};
export default SettingsPage;
