import React, { useEffect } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { Maximize2, Sparkles, X } from 'lucide-react';
import clsx from 'clsx';
import { useAIChat } from '../../context/AIChatContext';
import { VceLogo } from '../common/VceLogo';
import { AISmartCopilotPanel } from './AISmartCopilotPanel';
import { setNativeSwipeRefreshEnabled, triggerNativeHaptic } from '../../utils/nativeBridge';

export const FloatingAIChat: React.FC = () => {
  const { isFloatingOpen, closeFloating, toggleFloating, focusComposer } = useAIChat();
  const location = useLocation();
  const navigate = useNavigate();

  const isHiddenRoute =
    location.pathname === '/login' ||
    location.pathname.startsWith('/ai-chat');

  // Auto-close floating sheet when navigating into dedicated /ai-chat or /login
  useEffect(() => {
    if (isHiddenRoute && isFloatingOpen) {
      closeFloating();
    }
  }, [isHiddenRoute, isFloatingOpen, closeFloating]);

  // Escape handling & mobile body-scroll lock + native SwipeRefresh guard
  useEffect(() => {
    if (!isFloatingOpen || isHiddenRoute) {
      setNativeSwipeRefreshEnabled(true);
      return;
    }

    setNativeSwipeRefreshEnabled(false);
    focusComposer();

    const isMobileViewport = window.innerWidth <= 768;
    const prevOverflow = document.body.style.overflow;
    if (isMobileViewport) {
      document.body.style.overflow = 'hidden';
    }

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        // Yield if a higher-priority modal (CommandPalette, QuickEntry, etc.) is open above
        const modalOnTop = document.querySelector('.modal-backdrop.open');
        if (modalOnTop) return;
        e.preventDefault();
        closeFloating();
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => {
      window.removeEventListener('keydown', handleKeyDown);
      if (isMobileViewport) {
        document.body.style.overflow = prevOverflow;
      }
      setNativeSwipeRefreshEnabled(true);
    };
  }, [isFloatingOpen, isHiddenRoute, closeFloating, focusComposer]);

  if (isHiddenRoute) {
    return null;
  }

  const handleFabClick = () => {
    triggerNativeHaptic(12);
    toggleFloating();
  };

  const handleExpandToFullView = () => {
    triggerNativeHaptic(10);
    closeFloating();
    navigate('/ai-chat');
  };

  return (
    <>
      {/* Mobile-only backdrop scrim (non-blocking on desktop > 768px) */}
      {isFloatingOpen && (
        <div
          className="ai-fab-backdrop"
          onClick={closeFloating}
          aria-hidden="true"
        />
      )}

      {/* Floating AI Chat Sheet / Mobile Full-Height Bottom Sheet */}
      {isFloatingOpen && (
        <section
          id="ai-floating-sheet"
          role="dialog"
          aria-modal="true"
          aria-labelledby="ai-floating-sheet-title"
          className="ai-fab-sheet open"
        >
          <header className="ai-fab-sheet-header">
            <div className="ai-fab-sheet-brand">
              <div className="ai-fab-sheet-logo-wrap" aria-hidden="true">
                <VceLogo height={15} />
              </div>
              <div style={{ minWidth: 0 }}>
                <h2 id="ai-floating-sheet-title" className="ai-fab-sheet-title">
                  VCE AI Assistant
                </h2>
                <p className="ai-fab-sheet-subtitle font-gujarati">
                  AI સહાયક • Discuss Ledger &amp; Smart Entry
                </p>
              </div>
            </div>

            <div className="ai-fab-sheet-actions">
              <button
                type="button"
                className="btn btn-secondary btn-sm ai-sheet-expand-btn"
                onClick={handleExpandToFullView}
                aria-label="Expand to Full View"
                title="Expand to Full View"
              >
                <Maximize2 size={13} />
                <span>Full View</span>
              </button>
              <button
                type="button"
                className="btn btn-ghost btn-icon ai-sheet-close-btn"
                onClick={closeFloating}
                aria-label="Close AI Assistant"
                title="Close (Esc)"
              >
                <X size={17} />
              </button>
            </div>
          </header>

          <div className="ai-fab-sheet-body">
            <AISmartCopilotPanel variant="floating" onClose={closeFloating} />
          </div>
        </section>
      )}

      {/* Bottom-Right VCE Logo Floating Action Button */}
      <button
        type="button"
        id="btn-vce-ai-fab"
        className={clsx('ai-fab-trigger', isFloatingOpen && 'is-open')}
        onClick={handleFabClick}
        aria-label={isFloatingOpen ? 'Close VCE AI Assistant' : 'Open VCE AI Assistant (Ctrl+Shift+A)'}
        aria-expanded={isFloatingOpen}
        aria-controls="ai-floating-sheet"
        title="VCE AI Assistant (Ctrl+Shift+A)"
      >
        <span className="ai-fab-logo-inner">
          <VceLogo height={18} />
        </span>
        <span className="ai-fab-badge" aria-hidden="true">
          <Sparkles size={11} strokeWidth={2.4} />
        </span>
      </button>
    </>
  );
};
