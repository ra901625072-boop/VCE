import React, { createContext, useContext, useState, useCallback, useRef } from 'react';
import { CheckCircle2, AlertCircle, Info, AlertTriangle, X } from 'lucide-react';

export type ToastType = 'success' | 'error' | 'info' | 'warning';

export interface ToastAction {
  label: string;
  onClick: () => void;
}

interface ToastItem {
  id: string;
  type: ToastType;
  message: string;
  action?: ToastAction;
  exiting?: boolean;
}

interface ToastContextType {
  toasts: ToastItem[];
  showToast: (message: string, type?: ToastType, action?: ToastAction) => void;
  removeToast: (id: string) => void;
  success: (message: string, action?: ToastAction) => void;
  error: (message: string) => void;
  info: (message: string) => void;
  warning: (message: string) => void;
}

const ToastContext = createContext<ToastContextType | undefined>(undefined);

export const ToastProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [toasts, setToasts] = useState<ToastItem[]>([]);
  const timersRef = useRef<Record<string, number>>({});

  const clearTimer = (id: string) => {
    if (timersRef.current[id]) {
      window.clearTimeout(timersRef.current[id]);
      delete timersRef.current[id];
    }
  };

  const removeToast = useCallback((id: string) => {
    clearTimer(id);
    setToasts((prev) => prev.map((t) => (t.id === id ? { ...t, exiting: true } : t)));
    window.setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== id));
    }, 150);
  }, []);

  const scheduleRemoval = useCallback(
    (id: string, durationMs: number) => {
      clearTimer(id);
      timersRef.current[id] = window.setTimeout(() => removeToast(id), durationMs);
    },
    [removeToast]
  );

  const showToast = useCallback(
    (message: string, type: ToastType = 'info', action?: ToastAction) => {
      const id = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`;
      const durationMs = action ? 5000 : 4000;
      setToasts((prev) => [...prev.slice(-3), { id, type, message, action }]);
      scheduleRemoval(id, durationMs);
    },
    [scheduleRemoval]
  );

  const success = useCallback((msg: string, action?: ToastAction) => showToast(msg, 'success', action), [showToast]);
  const error = useCallback((msg: string) => showToast(msg, 'error'), [showToast]);
  const info = useCallback((msg: string) => showToast(msg, 'info'), [showToast]);
  const warning = useCallback((msg: string) => showToast(msg, 'warning'), [showToast]);

  const toneMap: Record<ToastType, { border: string; icon: React.ReactNode }> = {
    success: { border: 'var(--revenue-solid)', icon: <CheckCircle2 size={18} color="var(--revenue-text)" style={{ flexShrink: 0 }} /> },
    error: { border: 'var(--expense-solid)', icon: <AlertCircle size={18} color="var(--expense-text)" style={{ flexShrink: 0 }} /> },
    warning: { border: 'var(--warning-solid)', icon: <AlertTriangle size={18} color="var(--warning-text)" style={{ flexShrink: 0 }} /> },
    info: { border: 'var(--accent-solid)', icon: <Info size={18} color="var(--accent-text)" style={{ flexShrink: 0 }} /> },
  };

  return (
    <ToastContext.Provider value={{ toasts, showToast, removeToast, success, error, info, warning }}>
      {children}
      <div
        aria-live="polite"
        style={{
          position: 'fixed',
          top: '16px',
          right: '16px',
          zIndex: 9999,
          display: 'flex',
          flexDirection: 'column',
          gap: '8px',
          maxWidth: '380px',
          width: 'calc(100vw - 32px)',
          pointerEvents: 'none',
        }}
      >
        {toasts.map((toast) => {
          const tone = toneMap[toast.type];
          return (
            <div
              key={toast.id}
              role={toast.type === 'error' ? 'alert' : 'status'}
              className={toast.exiting ? 'toast-exit' : 'toast-enter'}
              onMouseEnter={() => clearTimer(toast.id)}
              onMouseLeave={() => scheduleRemoval(toast.id, toast.action ? 5000 : 4000)}
              style={{
                pointerEvents: 'auto',
                display: 'flex',
                alignItems: 'center',
                gap: '10px',
                padding: '12px 14px',
                borderRadius: 'var(--radius-md)',
                backgroundColor: 'var(--bg-elevated)',
                border: '1px solid var(--border-default)',
                borderLeft: `3px solid ${tone.border}`,
                boxShadow: 'var(--shadow-3)',
                color: 'var(--text-primary)',
                fontSize: 'var(--text-small)',
                fontWeight: 500,
              }}
            >
              {tone.icon}
              <div style={{ flex: 1, lineHeight: 1.4 }}>{toast.message}</div>
              {toast.action && (
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  style={{ color: 'var(--accent-text)', padding: '0 8px', minHeight: '28px' }}
                  onClick={() => {
                    toast.action?.onClick();
                    removeToast(toast.id);
                  }}
                >
                  {toast.action.label}
                </button>
              )}
              <button
                type="button"
                onClick={() => removeToast(toast.id)}
                className="btn btn-ghost btn-icon"
                style={{ width: '28px', minWidth: '28px', height: '28px', minHeight: '28px', color: 'var(--text-muted)' }}
                aria-label="Dismiss notification"
              >
                <X size={14} />
              </button>
            </div>
          );
        })}
      </div>
    </ToastContext.Provider>
  );
};

export const useToast = (): ToastContextType => {
  const context = useContext(ToastContext);
  if (!context) {
    throw new Error('useToast must be used within a ToastProvider');
  }
  return context;
};
