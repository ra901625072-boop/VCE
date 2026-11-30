import React, { useState, useEffect, useRef } from 'react';
import { Outlet, Navigate, useNavigate, useLocation } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import { Sidebar } from './Sidebar';
import { TopBar } from './TopBar';
import { MobileDrawer } from './MobileDrawer';
import { MobileBottomNav } from './MobileBottomNav';
import { QuickEntryModal } from '../common/QuickEntryModal';
import { CommandPalette } from '../common/CommandPalette';

export const AppLayout: React.FC = () => {
  const { isAuthenticated } = useAuth();
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);
  const [quickEntryOpen, setQuickEntryOpen] = useState(false);
  const [commandOpen, setCommandOpen] = useState(false);
  const gChordRef = useRef<number>(0);
  const navigate = useNavigate();
  const location = useLocation();

  // Global Keyboard Shortcuts: Cmd/Ctrl+K Command Palette, ? Quick Entry, G + key Chord Navigation
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setCommandOpen((prev) => !prev);
        return;
      }

      const activeEl = document.activeElement;
      const isInput =
        activeEl?.tagName === 'INPUT' ||
        activeEl?.tagName === 'TEXTAREA' ||
        activeEl?.tagName === 'SELECT' ||
        (activeEl as HTMLElement)?.isContentEditable;

      if (isInput || commandOpen) return;

      if (e.key === '?') {
        e.preventDefault();
        setQuickEntryOpen(true);
        return;
      }

      const key = e.key.toLowerCase();
      const now = Date.now();
      if (key === 'g') {
        gChordRef.current = now;
        return;
      }

      if (now - gChordRef.current < 1000) {
        gChordRef.current = 0;
        if (key === 'd') navigate('/dashboard');
        else if (key === 'w') navigate('/work');
        else if (key === 'c') navigate('/citizens');
        else if (key === 'r') navigate('/rojmel');
        else if (key === 't' || key === 'p') navigate('/transactions');
        else if (key === 'a') navigate('/reports');
        else if (key === 's') navigate('/settings');
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [navigate, commandOpen]);

  if (!isAuthenticated) {
    return <Navigate to={`/login?redirect=${encodeURIComponent(location.pathname + location.search)}`} replace />;
  }

  const getHeaderInfo = () => {
    const p = location.pathname;
    if (p.includes('/work')) {
      return {
        title: 'Applications & Services (અરજીઓ)',
        subtitle: 'Token tracking, service delivery, and fee collection ledger',
        badge: undefined,
      };
    }
    if (p.includes('/citizens') || p.includes('/people')) {
      return {
        title: 'Citizens & Khata (નાગરિક ખાતાવહી)',
        subtitle: 'Resident records, land khata numbers, and outstanding balance accounts',
        badge: undefined,
      };
    }
    if (p.includes('/rojmel')) {
      return {
        title: 'Daily Rojmel (દૈનિક રોજમેળ)',
        subtitle: 'e-Gram Vishwagram Center — Cash & Digital Daily Tally',
        badge: undefined,
      };
    }
    if (p.includes('/transactions')) {
      return {
        title: 'Transactions & Cash Flow (લેવડદેવડ)',
        subtitle: 'Receipts, citizen fee settlements, and center expense journal',
        badge: undefined,
      };
    }
    if (p.includes('/reports')) {
      return {
        title: 'Reports & Audit (રિપોર્ટ્સ)',
        subtitle: 'Revenue, expenses, P&L statement, village ledger audit, and Taluka claims',
        badge: undefined,
      };
    }
    if (p.includes('/settings')) {
      return {
        title: 'Center Settings (સેટિંગ્સ)',
        subtitle: 'Gram Panchayat profile, portal wallets, categories, and display preferences',
        badge: undefined,
      };
    }
    return {
      title: 'e-Gram Center Dashboard (ડેશબોર્ડ)',
      subtitle: 'ગુજરાત સરકાર • પંચાયત, ગ્રામ ગૃહનિર્માણ અને ગ્રામ વિકાસ વિભાગ | e-Gram Vishwagram Project',
      badge: 'Live Center',
    };
  };

  const headerInfo = getHeaderInfo();

  return (
    <div className="app-container">
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>

      <div id="sidebar-container">
        <Sidebar onOpenQuickEntry={() => setQuickEntryOpen(true)} />
      </div>

      <MobileDrawer isOpen={mobileDrawerOpen} onClose={() => setMobileDrawerOpen(false)} />

      <div className="main-wrapper">
        <TopBar
          onToggleMobileDrawer={() => setMobileDrawerOpen(true)}
          onOpenCommandPalette={() => setCommandOpen(true)}
          title={headerInfo.title}
          subtitle={headerInfo.subtitle}
          badge={headerInfo.badge}
        />

        <main id="main-content" className="content-area route-view" key={location.pathname}>
          <Outlet />
        </main>
      </div>

      <MobileBottomNav onOpenQuickEntry={() => setQuickEntryOpen(true)} />

      <QuickEntryModal isOpen={quickEntryOpen} onClose={() => setQuickEntryOpen(false)} />
      <CommandPalette
        isOpen={commandOpen}
        onClose={() => setCommandOpen(false)}
        onOpenQuickEntry={() => setQuickEntryOpen(true)}
      />
    </div>
  );
};
export default AppLayout;
