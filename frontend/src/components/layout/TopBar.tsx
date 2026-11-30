import React from 'react';
import { Menu, Search } from 'lucide-react';
import { useConnection } from '../../context/ConnectionContext';
import { ThemeToggleButton } from '../../context/ThemeContext';
import { Badge } from '../common/Badge';

interface TopBarProps {
  onToggleMobileDrawer: () => void;
  onOpenCommandPalette?: () => void;
  title?: string;
  subtitle?: string;
  badge?: string;
  children?: React.ReactNode;
}

export const TopBar: React.FC<TopBarProps> = ({
  onToggleMobileDrawer,
  onOpenCommandPalette,
  title = 'e-Gram Center Dashboard',
  subtitle = 'ગુજરાત સરકાર • પંચાયત, ગ્રામ ગૃહનિર્માણ અને ગ્રામ વિકાસ વિભાગ | e-Gram Vishwagram Project',
  badge,
  children,
}) => {
  const { status, latencyMs } = useConnection();

  const isConnected = status === 'online';
  const isChecking = status === 'checking';

  return (
    <header className="topbar">
      <div className="topbar-left">
        <button
          onClick={onToggleMobileDrawer}
          className="btn-mobile-hamburger hide-on-desktop"
          aria-label="Open navigation menu"
          type="button"
        >
          <Menu size={20} strokeWidth={1.75} />
        </button>

        <div className="topbar-title-group">
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <h1 className="topbar-title">{title}</h1>
            {badge && (
              <Badge tone="accent" shape="tag">
                {badge}
              </Badge>
            )}
          </div>
          {subtitle && <span className="topbar-subtitle">{subtitle}</span>}
        </div>
      </div>

      <div className="topbar-right">
        {onOpenCommandPalette && (
          <button
            type="button"
            onClick={onOpenCommandPalette}
            className="btn btn-secondary btn-sm"
            aria-label="Open command palette"
            title="Search & Commands (Ctrl+K)"
            style={{ gap: '6px' }}
          >
            <Search size={14} strokeWidth={2} />
            <span className="desktop-only-inline" style={{ color: 'var(--text-muted)', fontWeight: 500 }}>
              Search...
            </span>
            <span className="nav-kbd-hint desktop-only-inline">Ctrl+K</span>
          </button>
        )}

        <div
          className={`topbar-status-pill ${isConnected ? '' : isChecking ? 'checking' : 'offline'}`}
          title={
            isConnected
              ? `Server Connected (${latencyMs ? `${latencyMs}ms` : 'ok'})`
              : isChecking
              ? 'Connecting to backend...'
              : 'Server Offline'
          }
        >
          <span className="status-dot" aria-hidden="true" />
          <span className="status-label desktop-only-inline">
            {isConnected ? 'Online' : isChecking ? 'Connecting' : 'Offline'}
          </span>
        </div>

        <ThemeToggleButton id="btn-theme-switch-top" />

        {children}
      </div>
    </header>
  );
};
export default TopBar;
