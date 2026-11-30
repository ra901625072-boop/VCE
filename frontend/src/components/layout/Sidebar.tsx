import React, { useState } from 'react';
import { NavLink } from 'react-router-dom';
import {
  LayoutDashboard,
  FileText,
  Users,
  BookOpen,
  Receipt,
  BarChart3,
  Settings,
  Smartphone,
  Sparkles,
  Plus,
  LogOut,
} from 'lucide-react';
import { useAuth } from '../../context/AuthContext';
import { VceLogo } from '../common/VceLogo';
import { ConfirmDialog } from '../common/ConfirmDialog';

interface SidebarProps {
  onOpenQuickEntry: () => void;
}

export const Sidebar: React.FC<SidebarProps> = ({ onOpenQuickEntry }) => {
  const { user, shiftRemainingFormatted, logout } = useAuth();
  const [logoutConfirmOpen, setLogoutConfirmOpen] = useState(false);

  const isNative =
    typeof (window as any).AndroidBridge !== 'undefined' ||
    navigator.userAgent.includes('VCE-Android-Native') ||
    window.location.search.includes('native=true') ||
    document.documentElement.classList.contains('is-native-app');

  return (
    <>
      <aside className="sidebar" id="app-sidebar">
        <div className="sidebar-brand">
          <div style={{ display: 'flex', alignItems: 'center', gap: '12px', flex: 1, overflow: 'hidden' }}>
            <VceLogo height={24} />
            <div style={{ height: '18px', width: '1px', background: 'var(--border-default)' }} />
            <div className="brand-text-block">
              <span className="brand-title">Pali</span>
              <span className="brand-subtitle">e-Gram Center</span>
            </div>
          </div>
        </div>

        <nav className="sidebar-nav" aria-label="Primary Navigation">
          <div className="nav-section-title">Overview</div>
          <NavLink to="/dashboard" className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`} title="Dashboard (ડેશબોર્ડ)">
            <div className="nav-item-content">
              <LayoutDashboard size={17} />
              <span>Dashboard</span>
            </div>
            <span className="nav-kbd-hint">G D</span>
          </NavLink>

          <div className="nav-section-title" style={{ marginTop: '8px' }}>
            Services &amp; Citizens
          </div>
          <NavLink to="/work" className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`} title="Applications (અરજીઓ)">
            <div className="nav-item-content">
              <FileText size={17} />
              <span>Applications</span>
            </div>
            <span className="nav-kbd-hint">G W</span>
          </NavLink>

          <NavLink to="/citizens" className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`} title="Citizens & Khata (નાગરિક ખાતાવહી)">
            <div className="nav-item-content">
              <Users size={17} />
              <span>Citizens &amp; Khata</span>
            </div>
            <span className="nav-kbd-hint">G C</span>
          </NavLink>

          <div className="nav-section-title" style={{ marginTop: '8px' }}>
            Daily Financials
          </div>
          <NavLink to="/rojmel" className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`} title="Daily Rojmel (દૈનિક રોજમેળ)">
            <div className="nav-item-content">
              <BookOpen size={17} />
              <span>Daily Rojmel</span>
            </div>
            <span className="nav-kbd-hint">G R</span>
          </NavLink>

          <NavLink to="/transactions" className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`} title="Transactions Journal">
            <div className="nav-item-content">
              <Receipt size={17} />
              <span>Transactions</span>
            </div>
            <span className="nav-kbd-hint">G T</span>
          </NavLink>

          <div className="nav-section-title" style={{ marginTop: '8px' }}>
            Reports &amp; Admin
          </div>
          <NavLink to="/reports" className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`} title="Reports & Audit (રિપોર્ટ્સ)">
            <div className="nav-item-content">
              <BarChart3 size={17} />
              <span>Reports &amp; Audit</span>
            </div>
            <span className="nav-kbd-hint">G A</span>
          </NavLink>

          <NavLink to="/settings" className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`} title="Center Settings (સેટિંગ્સ)">
            <div className="nav-item-content">
              <Settings size={17} />
              <span>Settings</span>
            </div>
            <span className="nav-kbd-hint">G S</span>
          </NavLink>

          <div className="nav-section-title" style={{ marginTop: '8px' }}>
            AI Assistant
          </div>
          <NavLink to="/ai-chat" className={({ isActive }) => `nav-item ${isActive ? 'active' : ''}`} title="AI Chat & Copilot (AI સહાયક)">
            <div className="nav-item-content">
              <Sparkles size={17} />
              <span>AI Chat &amp; Copilot</span>
            </div>
            <span className="nav-kbd-hint">G I</span>
          </NavLink>

          {!isNative && (
            <a
              href="/download/apk"
              className="nav-item apk-download-option"
              download="VCE_Pali.apk"
              title="Download Android App (APK v2.0.0)"
            >
              <div className="nav-item-content">
                <Smartphone size={17} />
                <span>Android APK</span>
              </div>
              <span
                style={{
                  background: 'var(--revenue-subtle)',
                  color: 'var(--revenue-text)',
                  fontWeight: 600,
                  border: '1px solid var(--revenue-border)',
                  fontSize: 'var(--text-caption)',
                  padding: '1px 6px',
                  borderRadius: 'var(--radius-xs)',
                }}
              >
                v2.0
              </span>
            </a>
          )}
        </nav>

        <div className="sidebar-footer">
          <button
            className="btn btn-secondary"
            id="btn-quick-add"
            onClick={onOpenQuickEntry}
            type="button"
            style={{ width: '100%', justifyContent: 'space-between' }}
          >
            <span style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <Plus size={15} style={{ color: 'var(--accent-text)' }} />
              <span>Quick Entry</span>
            </span>
            <span className="nav-kbd-hint">?</span>
          </button>

          <div
            style={{
              padding: '8px 10px',
              background: 'var(--bg-elevated)',
              border: '1px solid var(--border-subtle)',
              borderRadius: 'var(--radius-sm)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'space-between',
              gap: '8px',
            }}
          >
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', overflow: 'hidden' }}>
              <div
                aria-hidden="true"
                style={{
                  width: '28px',
                  height: '28px',
                  borderRadius: 'var(--radius-full)',
                  background: 'var(--accent-subtle)',
                  border: '1px solid var(--accent-border)',
                  color: 'var(--accent-text)',
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  fontWeight: 700,
                  fontSize: 'var(--text-label)',
                  flexShrink: 0,
                }}
              >
                {((user?.full_name || user?.username || 'V')[0] || 'V').toUpperCase()}
              </div>
              <div style={{ overflow: 'hidden' }}>
                <div
                  style={{
                    fontSize: 'var(--text-small)',
                    fontWeight: 600,
                    color: 'var(--text-primary)',
                    whiteSpace: 'nowrap',
                    textOverflow: 'ellipsis',
                    overflow: 'hidden',
                  }}
                  title={user?.full_name || user?.username || 'VCE Operator'}
                >
                  {user?.full_name || user?.username || 'VCE Operator'}
                </div>
                <div
                  style={{
                    fontSize: 'var(--text-caption)',
                    color: 'var(--text-muted)',
                    fontWeight: 500,
                    display: 'flex',
                    alignItems: 'center',
                    gap: '5px',
                  }}
                >
                  <span
                    aria-hidden="true"
                    style={{
                      width: '6px',
                      height: '6px',
                      borderRadius: '50%',
                      background: 'var(--revenue-text)',
                      display: 'inline-block',
                    }}
                  />
                  <span id="sidebar-shift-status" className="font-tabular">
                    Shift: {shiftRemainingFormatted}
                  </span>
                </div>
              </div>
            </div>
            <button
              className="btn btn-ghost btn-icon"
              id="btn-sidebar-logout"
              title="Sign Out of e-Gram Workstation"
              aria-label="Sign Out"
              onClick={() => setLogoutConfirmOpen(true)}
              type="button"
              style={{ color: 'var(--text-muted)' }}
            >
              <LogOut size={15} />
            </button>
          </div>
        </div>
      </aside>

      <ConfirmDialog
        isOpen={logoutConfirmOpen}
        onClose={() => setLogoutConfirmOpen(false)}
        onConfirm={() => {
          setLogoutConfirmOpen(false);
          logout('logged_out');
        }}
        title="End Duty Shift?"
        message="You will be signed out of the Pali e-Gram workstation. Unsaved form drafts will be lost."
        confirmLabel="Sign Out"
        tone="danger"
      />
    </>
  );
};
export default Sidebar;
