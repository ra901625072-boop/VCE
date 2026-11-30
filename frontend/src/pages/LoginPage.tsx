import React, { useState, useEffect } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import {
  Clock,
  Download,
  ShieldCheck,
  FileText,
  BookOpen,
  Lock,
  User,
  Eye,
  EyeOff,
  AlertCircle,
  Info,
  CheckCircle2,
  ArrowRight,
  Phone,
  Smartphone,
  ArrowUpCircle,
} from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { ThemeToggleButton } from '../context/ThemeContext';
import { VceLogo } from '../components/common/VceLogo';

export const LoginPage: React.FC = () => {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [capsLockActive, setCapsLockActive] = useState(false);
  const [touched, setTouched] = useState<{ username?: boolean; password?: boolean }>({});
  const [alert, setAlert] = useState<{ message: string; type: 'error' | 'info' | 'success' } | null>(null);
  const [loading, setLoading] = useState(false);
  const [timeStr, setTimeStr] = useState('');

  const { login, isAuthenticated } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();

  const isNative =
    typeof (window as any).AndroidBridge !== 'undefined' ||
    navigator.userAgent.includes('VCE-Android-Native') ||
    window.location.search.includes('native=true') ||
    document.documentElement.classList.contains('is-native-app');

  useEffect(() => {
    const updateClock = () => {
      const now = new Date();
      setTimeStr(
        now.toLocaleTimeString('en-IN', {
          hour: '2-digit',
          minute: '2-digit',
          second: '2-digit',
          hour12: true,
        })
      );
    };
    updateClock();
    const interval = setInterval(updateClock, 1000);
    return () => clearInterval(interval);
  }, []);

  useEffect(() => {
    if (isAuthenticated) {
      const searchParams = new URLSearchParams(location.search);
      const redirect = searchParams.get('redirect') || '/dashboard';
      navigate(redirect, { replace: true });
    }
  }, [isAuthenticated, navigate, location]);

  useEffect(() => {
    const params = new URLSearchParams(location.search);
    if (params.get('expired') === '1') {
      setAlert({
        message: 'Your previous 8-hour shift session has expired. Please sign in to resume duty.',
        type: 'info',
      });
    } else if (params.get('logged_out') === '1') {
      setAlert({
        message: 'You have been successfully signed out of the e-Gram workstation.',
        type: 'success',
      });
    }
  }, [location.search]);

  const handleKeyEvent = (e: React.KeyboardEvent) => {
    if (e.getModifierState) {
      setCapsLockActive(e.getModifierState('CapsLock'));
    }
  };

  const usernameError = touched.username && !username.trim() ? 'Operator ID is required.' : '';
  const passwordError = touched.password && !password ? 'Password is required.' : '';

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setTouched({ username: true, password: true });
    setAlert(null);

    if (!username.trim() || !password) {
      return;
    }

    setLoading(true);
    try {
      await login({ username, password });
      const searchParams = new URLSearchParams(location.search);
      const redirect = searchParams.get('redirect') || '/dashboard';
      navigate(redirect, { replace: true });
    } catch (err: any) {
      let message = 'Invalid username or password. Please try again.';
      if (typeof err?.message === 'string') message = err.message;
      else if (typeof err === 'string') message = err;
      else if (err?.detail && typeof err.detail === 'string') message = err.detail;
      setAlert({ message, type: 'error' });
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="login-viewport">
      <header className="login-top-bar">
        <div className="brand-group">
          <a href="/" style={{ display: 'flex', alignItems: 'center', gap: '12px', textDecoration: 'none' }}>
            <VceLogo height={28} className="login-brand-logo" />
            <div style={{ height: '20px', width: '1px', background: 'var(--border-default)' }} />
            <div>
              <div className="brand-meta-title">
                e-Gram Vishwagram <br className="mobile-only-break" />Project
              </div>
              <div className="brand-meta-sub font-gujarati">ગુજરાત સરકાર • પંચાયત વિભાગ</div>
            </div>
          </a>
        </div>

        <div className="top-controls-group">
          <div className="live-clock-badge font-tabular" id="live-datetime">
            <Clock size={13} strokeWidth={2} />
            <span id="header-time-text">{timeStr || 'IST'}</span>
          </div>

          {!isNative && (
            <a
              href="/download/apk"
              className="btn btn-secondary btn-sm apk-download-option"
              download="VCE_Pali.apk"
              title="Download VCE Pali Android APK (v2.0.0)"
            >
              <Download size={14} style={{ color: 'var(--revenue-text)' }} />
              <span>Android App</span>
              <span
                style={{
                  background: 'var(--revenue-subtle)',
                  color: 'var(--revenue-text)',
                  fontSize: 'var(--text-caption)',
                  padding: '1px 5px',
                  borderRadius: 'var(--radius-xs)',
                  border: '1px solid var(--revenue-border)',
                }}
              >
                v2.0
              </span>
            </a>
          )}

          <ThemeToggleButton id="btn-theme-switch-login" />
        </div>
      </header>

      <main className="login-main-container">
        <div className="login-grid-shell">
          <section className="civic-hero-panel">
            <div>
              <div style={{ marginBottom: '28px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '12px' }}>
                <VceLogo height={44} />
                <div className="civic-tag-pill" style={{ marginBottom: 0 }}>
                  <ShieldCheck size={13} strokeWidth={2} />
                  <span>e-Gram Civic Network</span>
                </div>
              </div>

              <h1 className="civic-hero-title">Village Computer Entrepreneur Workstation</h1>
              <div className="civic-hero-gujarati font-gujarati">
                ઈ-ગ્રામ વિશ્વગ્રામ પ્રોજેક્ટ • ગ્રામ પંચાયત ડિજિટલ સેવા કેન્દ્ર
              </div>
              <p className="civic-hero-desc" style={{ maxWidth: '60ch' }}>
                Integrated operator console for Citizen G2C applications, Digital Gujarat certifications, 7/12 Land Records, and daily Rojmel double-entry financial accounting.
              </p>

              <div className="civic-features-stack">
                <div className="civic-feature-item">
                  <div className="feature-icon-box">
                    <FileText size={16} strokeWidth={1.75} />
                  </div>
                  <div className="feature-text-block">
                    <h4>G2C Citizen Service Processing</h4>
                    <p>AnyRoR 7/12 &amp; 8-A, Caste &amp; Income Certificates, iKhedut &amp; PM-Kisan portal operations.</p>
                  </div>
                </div>

                <div className="civic-feature-item">
                  <div className="feature-icon-box">
                    <Clock size={16} strokeWidth={1.75} />
                  </div>
                  <div className="feature-text-block">
                    <h4>8-Hour Shift Session Security</h4>
                    <p>Encrypted operator session tokens. Every transaction is auditable under your active duty shift.</p>
                  </div>
                </div>

                <div className="civic-feature-item">
                  <div className="feature-icon-box">
                    <BookOpen size={16} strokeWidth={1.75} />
                  </div>
                  <div className="feature-text-block">
                    <h4>Daily Rojmel &amp; Cash Reconciliation</h4>
                    <p>Zero-leakage integer-paise tracking and automated Panchayat share remittance receipts.</p>
                  </div>
                </div>
              </div>
            </div>

            <div className="civic-status-bar">
              <div className="status-live-indicator">
                <span className="pulse-dot" aria-hidden="true" />
                <span>e-Gram Portal: Live &amp; Operational</span>
              </div>
              <span className="font-mono">Workstation v2.0</span>
            </div>
          </section>

          <section className="terminal-card">
            <div className="terminal-header">
              <div className="terminal-badge">
                <Lock size={12} strokeWidth={2} style={{ color: 'var(--accent-text)' }} />
                <span>OPERATOR TERMINAL</span>
              </div>
              <h2 className="terminal-title">Operator Sign-In</h2>
              <p className="terminal-subtitle">Sign in with your assigned VCE credentials to initiate your 8-hour duty shift.</p>
            </div>

            <div className="terminal-body">
              {alert && (
                <div className={`login-alert ${alert.type}`} role="alert">
                  {alert.type === 'error' ? (
                    <AlertCircle size={16} style={{ flexShrink: 0, marginTop: '2px' }} />
                  ) : alert.type === 'info' ? (
                    <Info size={16} style={{ flexShrink: 0, marginTop: '2px' }} />
                  ) : (
                    <CheckCircle2 size={16} style={{ flexShrink: 0, marginTop: '2px' }} />
                  )}
                  <span>{alert.message}</span>
                </div>
              )}

              <form onSubmit={handleSubmit} noValidate>
                <div className="form-group" style={{ marginBottom: '16px' }}>
                  <label className="form-label" htmlFor="username">
                    Operator ID / Username{' '}
                    <span className="font-gujarati" style={{ fontWeight: 400, color: 'var(--text-muted)' }}>
                      (ઓપરેટર આઈડી)
                    </span>
                  </label>
                  <div className="input-field-wrap">
                    <span className="field-lead-icon" aria-hidden="true">
                      <User size={16} strokeWidth={1.75} />
                    </span>
                    <input
                      type="text"
                      id="username"
                      name="username"
                      className={`form-input-stylish ${usernameError ? 'is-invalid' : ''}`}
                      placeholder="Enter operator ID"
                      value={username}
                      onChange={(e) => setUsername(e.target.value)}
                      onBlur={() => setTouched((t) => ({ ...t, username: true }))}
                      aria-invalid={Boolean(usernameError)}
                      aria-describedby={usernameError ? 'username-error' : undefined}
                      autoComplete="username"
                      autoCapitalize="none"
                      autoCorrect="off"
                      required
                      spellCheck={false}
                    />
                  </div>
                  {usernameError && (
                    <div id="username-error" className="form-error">
                      {usernameError}
                    </div>
                  )}
                </div>

                <div className="form-group" style={{ marginBottom: '16px' }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
                    <label className="form-label" htmlFor="current-password" style={{ marginBottom: 0 }}>
                      Password{' '}
                      <span className="font-gujarati" style={{ fontWeight: 400, color: 'var(--text-muted)' }}>
                        (પાસવર્ડ)
                      </span>
                    </label>
                    <span style={{ fontSize: 'var(--text-caption)', color: 'var(--text-subtle)', display: 'flex', alignItems: 'center', gap: '4px' }}>
                      <Lock size={11} strokeWidth={2} />
                      <span>Encrypted Session</span>
                    </span>
                  </div>
                  <div className="input-field-wrap">
                    <span className="field-lead-icon" aria-hidden="true">
                      <Lock size={16} strokeWidth={1.75} />
                    </span>
                    <input
                      type={showPassword ? 'text' : 'password'}
                      id="current-password"
                      name="password"
                      className={`form-input-stylish ${passwordError ? 'is-invalid' : ''}`}
                      placeholder="Enter password"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      onBlur={() => setTouched((t) => ({ ...t, password: true }))}
                      onKeyDown={handleKeyEvent}
                      onKeyUp={handleKeyEvent}
                      aria-invalid={Boolean(passwordError)}
                      aria-describedby={passwordError ? 'password-error' : undefined}
                      autoComplete="current-password"
                      required
                    />
                    <button
                      type="button"
                      className="btn-toggle-eye"
                      onClick={() => setShowPassword(!showPassword)}
                      aria-label={showPassword ? 'Hide password' : 'Show password'}
                      title={showPassword ? 'Hide password' : 'Show password'}
                    >
                      {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                    </button>
                  </div>
                  {passwordError && (
                    <div id="password-error" className="form-error">
                      {passwordError}
                    </div>
                  )}
                  {capsLockActive && (
                    <div className="caps-indicator">
                      <ArrowUpCircle size={13} />
                      <span>Caps Lock is ON</span>
                    </div>
                  )}
                </div>

                <div className="shift-duty-card">
                  <Clock size={16} strokeWidth={2} style={{ color: 'var(--accent-text)', flexShrink: 0, marginTop: '2px' }} />
                  <div>
                    <h5>Shift Session: 8 Hours Active Validity</h5>
                    <p>Your session remains active for 8 hours of active duty. Automatic log-out occurs upon shift expiry.</p>
                  </div>
                </div>

                <button type="submit" className="btn-submit-workstation" disabled={loading}>
                  {loading ? (
                    <div className="btn-loading-spinner" />
                  ) : (
                    <>
                      <span>Sign In to Workstation</span>
                      <ArrowRight size={16} strokeWidth={2.25} />
                    </>
                  )}
                </button>
              </form>

              {!isNative && (
                <div
                  className="apk-download-option"
                  style={{
                    marginTop: '20px',
                    padding: '12px 14px',
                    background: 'var(--bg-elevated)',
                    border: '1px solid var(--border-subtle)',
                    borderRadius: 'var(--radius-sm)',
                    display: 'flex',
                    alignItems: 'center',
                    justifyContent: 'space-between',
                    gap: '12px',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '10px', minWidth: 0 }}>
                    <div
                      style={{
                        width: '34px',
                        height: '34px',
                        borderRadius: 'var(--radius-sm)',
                        background: 'var(--accent-subtle)',
                        border: '1px solid var(--accent-border)',
                        display: 'flex',
                        alignItems: 'center',
                        justifyContent: 'center',
                        color: 'var(--accent-text)',
                        flexShrink: 0,
                      }}
                    >
                      <Smartphone size={17} />
                    </div>
                    <div style={{ minWidth: 0 }}>
                      <div style={{ fontSize: 'var(--text-small)', fontWeight: 600, color: 'var(--text-primary)', whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                        Android Mobile Workstation
                      </div>
                      <div style={{ fontSize: 'var(--text-caption)', color: 'var(--text-muted)' }}>Direct APK v2.0.0 (14.53 MB)</div>
                    </div>
                  </div>
                  <a href="/download/apk" download="VCE_Pali.apk" className="btn btn-primary btn-sm">
                    <Download size={13} />
                    <span>Download APK</span>
                  </a>
                </div>
              )}

              <div className="terminal-footer-notes">
                <span style={{ display: 'flex', alignItems: 'center', gap: '5px' }}>
                  <Phone size={12} />
                  <span>
                    Helpline: <strong className="font-tabular">1800-233-0101</strong>
                  </span>
                </span>
                <span>Govt of Gujarat • IT Act 2000</span>
              </div>
            </div>
          </section>
        </div>
      </main>
    </div>
  );
};
