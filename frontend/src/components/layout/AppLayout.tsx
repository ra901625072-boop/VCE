import React, { useState, useEffect, useRef, useCallback } from 'react';
import { Outlet, Navigate, useNavigate, useLocation } from 'react-router-dom';
import { useAuth } from '../../context/AuthContext';
import { AIChatProvider, useAIChat } from '../../context/AIChatContext';
import { Sidebar } from './Sidebar';
import { TopBar } from './TopBar';
import { MobileDrawer } from './MobileDrawer';
import { MobileBottomNav } from './MobileBottomNav';
import { QuickEntryModal } from '../common/QuickEntryModal';
import { CommandPalette } from '../common/CommandPalette';
import { FloatingAIChat } from '../ai/FloatingAIChat';

const AppLayoutShell: React.FC = () => {
  const [mobileDrawerOpen, setMobileDrawerOpen] = useState(false);
  const [quickEntryOpen, setQuickEntryOpen] = useState(false);
  const [commandOpen, setCommandOpen] = useState(false);
  const gChordRef = useRef<number>(0);
  const navigate = useNavigate();
  const location = useLocation();

  const { isFloatingOpen, closeFloating, toggleFloating, focusComposer } = useAIChat();

  const handleToggleAICopilot = useCallback(() => {
    if (location.pathname.startsWith('/ai-chat')) {
      focusComposer();
      return;
    }
    toggleFloating();
  }, [location.pathname, focusComposer, toggleFloating]);

  // Global Keyboard Shortcuts: Cmd/Ctrl+K Command Palette, Ctrl+Shift+A AI Sheet, ? Quick Entry, G + key Chord Navigation
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setCommandOpen((prev) => !prev);
        return;
      }

      if ((e.metaKey || e.ctrlKey) && e.shiftKey && e.key.toLowerCase() === 'a') {
        e.preventDefault();
        handleToggleAICopilot();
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
        else if (key === 'i') navigate('/ai-chat');
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [navigate, commandOpen, handleToggleAICopilot]);

  // Android Native Hardware Back Callback: close open overlays/sheets before WebView history navigation
  useEffect(() => {
    window.vceHandleNativeBack = () => {
      if (commandOpen) {
        setCommandOpen(false);
        return true;
      }
      if (quickEntryOpen) {
        setQuickEntryOpen(false);
        return true;
      }
      if (mobileDrawerOpen) {
        setMobileDrawerOpen(false);
        return true;
      }
      if (isFloatingOpen) {
        closeFloating();
        return true;
      }
      if (document.querySelector('.modal-backdrop.open')) {
        window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
        return true;
      }
      return false;
    };

    return () => {
      window.vceHandleNativeBack = undefined;
    };
  }, [commandOpen, quickEntryOpen, mobileDrawerOpen, isFloatingOpen, closeFloating]);

  // Track mobile soft-keyboard visibility so fixed bottom bars never crowd the sticky chat composer
  useEffect(() => {
    let baseHeight = window.innerHeight;

    const updateKeyboardClass = () => {
      if (window.innerWidth > 768) {
        document.documentElement.classList.remove('vce-keyboard-open');
        return;
      }
      const active = document.activeElement;
      const isTextFocused =
        active?.tagName === 'INPUT' ||
        active?.tagName === 'TEXTAREA' ||
        (active as HTMLElement)?.isContentEditable;
      const currentHeight = window.visualViewport?.height ?? window.innerHeight;
      if (currentHeight > baseHeight) {
        baseHeight = currentHeight;
      }
      const keyboardVisible = Boolean(isTextFocused) && baseHeight - currentHeight > 140;
      document.documentElement.classList.toggle('vce-keyboard-open', keyboardVisible);
    };

    const handleOrientation = () => {
      baseHeight = window.innerHeight;
      document.documentElement.classList.remove('vce-keyboard-open');
    };

    window.addEventListener('resize', updateKeyboardClass);
    window.addEventListener('orientationchange', handleOrientation);
    window.visualViewport?.addEventListener('resize', updateKeyboardClass);
    document.addEventListener('focusin', updateKeyboardClass);
    document.addEventListener('focusout', updateKeyboardClass);

    return () => {
      window.removeEventListener('resize', updateKeyboardClass);
      window.removeEventListener('orientationchange', handleOrientation);
      window.visualViewport?.removeEventListener('resize', updateKeyboardClass);
      document.removeEventListener('focusin', updateKeyboardClass);
      document.removeEventListener('focusout', updateKeyboardClass);
      document.documentElement.classList.remove('vce-keyboard-open');
    };
  }, []);

  const getHeaderInfo = () => {
    const p = location.pathname;
    if (p.includes('/ai-chat')) {
      return {
        title: 'VCE AI Assistant (AI સહાયક)',
        subtitle: 'Discuss ledger insights, Gujarati/English queries, and smart entry drafts',
        badge: undefined,
      };
    }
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
      <FloatingAIChat />

      <QuickEntryModal isOpen={quickEntryOpen} onClose={() => setQuickEntryOpen(false)} />
      <CommandPalette
        isOpen={commandOpen}
        onClose={() => setCommandOpen(false)}
        onOpenQuickEntry={() => setQuickEntryOpen(true)}
        onOpenAICopilot={handleToggleAICopilot}
      />
    </div>
  );
};

export const AppLayout: React.FC = () => {
  const { isAuthenticated } = useAuth();
  const location = useLocation();

  if (!isAuthenticated) {
    return <Navigate to={`/login?redirect=${encodeURIComponent(location.pathname + location.search)}`} replace />;
  }

  return (
    <AIChatProvider>
      <AppLayoutShell />
    </AIChatProvider>
  );
};
export default AppLayout;
