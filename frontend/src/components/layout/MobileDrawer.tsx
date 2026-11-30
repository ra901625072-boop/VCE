import React, { useEffect, useState } from 'react';
import { NavLink } from 'react-router-dom';
import {
  X,
  LayoutDashboard,
  FileText,
  Users,
  BookOpen,
  Receipt,
  BarChart3,
  Settings,
  Smartphone,
  Sparkles,
  LogOut,
  Clock,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { VceLogo } from '../common/VceLogo';
import { ConfirmDialog } from '../common/ConfirmDialog';

interface MobileDrawerProps {
  isOpen: boolean;
  onClose: () => void;
}

export const MobileDrawer: React.FC<MobileDrawerProps> = ({ isOpen, onClose }) => {
  const { user, shiftRemainingFormatted, logout } = useAuth();
  const [logoutConfirmOpen, setLogoutConfirmOpen] = useState(false);

  const isNative =
    typeof (window as any).AndroidBridge !== 'undefined' ||
    navigator.userAgent.includes('VCE-Android-Native') ||
    window.location.search.includes('native=true') ||
    document.documentElement.classList.contains('is-native-app');

  useEffect(() => {
    if (!isOpen) return;
    document.body.style.overflow = 'hidden';
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      document.body.style.overflow = '';
      window.removeEventListener('keydown', onKeyDown);
    };
  }, [isOpen, onClose]);

  if (!isOpen && !logoutConfirmOpen) return null;

  const navItems = [
    { to: '/dashboard', label: 'Dashboard (ડેશબોર્ડ)', icon: <LayoutDashboard size={18} strokeWidth={1.75} /> },
    { to: '/work', label: 'Applications (અરજીઓ)', icon: <FileText size={18} strokeWidth={1.75} /> },
    { to: '/citizens', label: 'Citizens & Khata (નાગરિક ખાતાવહી)', icon: <Users size={18} strokeWidth={1.75} /> },
    { to: '/rojmel', label: 'Daily Rojmel (દૈનિક રોજમેળ)', icon: <BookOpen size={18} strokeWidth={1.75} /> },
    { to: '/transactions', label: 'Transactions Journal', icon: <Receipt size={18} strokeWidth={1.75} /> },
    { to: '/reports', label: 'Reports & Audit (રિપોર્ટ્સ)', icon: <BarChart3 size={18} strokeWidth={1.75} /> },
    { to: '/settings', label: 'Center Settings (સેટિંગ્સ)', icon: <Settings size={18} strokeWidth={1.75} /> },
    { to: '/ai-chat', label: 'AI Chat & Copilot (AI સહાયક)', icon: <Sparkles size={18} strokeWidth={1.75} /> },
  ];

  return (
    <>
      {isOpen && (
        <>
          <div className="mobile-drawer-scrim open" onClick={onClose} style={{ zIndex: 1100 }} />

          <aside
            role="dialog"
            aria-modal="true"
            aria-label="Mobile Navigation"
            className="sidebar mobile-open open"
            style={{
              position: 'fixed',
              top: 0,
              left: 0,
              bottom: 0,
              width: '280px',
              maxWidth: '82vw',
              backgroundColor: 'var(--bg-surface)',
              zIndex: 1101,
              display: 'flex',
              flexDirection: 'column',
              boxShadow: 'var(--shadow-4)',
              animation: 'slideInLeft var(--duration-normal) var(--ease-enter) forwards',
            }}
          >
            <div
              style={{
                padding: '16px 20px',
                borderBottom: '1px solid var(--border-subtle)',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'space-between',
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
                <VceLogo height={22} />
                <div>
                  <span style={{ fontSize: 'var(--text-h3)', fontWeight: 700, color: 'var(--text-primary)', display: 'block' }}>
                    Pali e-Gram
                  </span>
                  <span style={{ fontSize: 'var(--text-caption)', color: 'var(--accent-text)', fontWeight: 600, display: 'block' }}>
                    Mobile Workstation
                  </span>
                </div>
              </div>
              <button
                type="button"
                onClick={onClose}
                aria-label="Close menu"
                className="btn btn-ghost btn-icon"
                style={{ width: '44px', height: '44px', minWidth: '44px', minHeight: '44px' }}
              >
                <X size={18} />
              </button>
            </div>

            <nav style={{ padding: '12px 10px', flex: 1, overflowY: 'auto' }} aria-label="Mobile Menu Links">
              {navItems.map((item) => (
                <NavLink
                  key={item.to}
                  to={item.to}
                  onClick={onClose}
                  className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`}
                  style={{ minHeight: '44px', marginBottom: '2px' }}
                >
                  <div className="nav-item-content">
                    {item.icon}
                    <span>{item.label}</span>
                  </div>
                </NavLink>
              ))}

              {!isNative && (
                <a
                  href="/download/apk"
                  download="VCE_Pali.apk"
                  onClick={onClose}
                  className="apk-download-option"
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: '10px',
                    minHeight: '44px',
                    padding: '10px 12px',
                    borderRadius: 'var(--radius-sm)',
                    color: 'var(--revenue-text)',
                    textDecoration: 'none',
                    fontSize: 'var(--text-small)',
                    fontWeight: 600,
                    marginTop: '8px',
                    border: '1px dashed var(--revenue-border)',
                    background: 'var(--revenue-subtle)',
                  }}
                >
                  <Smartphone size={18} />
                  <span>Download Android APK</span>
                </a>
              )}
            </nav>

            <div style={{ padding: '14px 16px', borderTop: '1px solid var(--border-subtle)', background: 'var(--bg-elevated)' }}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                <div>
                  <div style={{ fontSize: 'var(--text-small)', fontWeight: 600, color: 'var(--text-primary)' }}>
                    {user?.full_name || user?.username || 'VCE Operator'}
                  </div>
                  <div style={{ fontSize: 'var(--text-caption)', color: 'var(--text-muted)', display: 'flex', alignItems: 'center', gap: '4px' }}>
                    <Clock size={12} />
                    <span className="font-tabular">Shift: {shiftRemainingFormatted}</span>
                  </div>
                </div>
                <button
                  type="button"
                  aria-label="Sign Out"
                  onClick={() => {
                    onClose();
                    setLogoutConfirmOpen(true);
                  }}
                  className="btn btn-ghost btn-icon"
                  style={{ width: '44px', height: '44px', minWidth: '44px', minHeight: '44px', color: 'var(--text-muted)' }}
                >
                  <LogOut size={16} />
                </button>
              </div>
            </div>
          </aside>
        </>
      )}

      <ConfirmDialog
        isOpen={logoutConfirmOpen}
        onClose={() => setLogoutConfirmOpen(false)}
        onConfirm={() => {
          setLogoutConfirmOpen(false);
          logout('logged_out');
        }}
        title="End Duty Shift?"
        message="You will be signed out of the Pali e-Gram workstation."
        confirmLabel="Sign Out"
        tone="danger"
      />
    </>
  );
};
