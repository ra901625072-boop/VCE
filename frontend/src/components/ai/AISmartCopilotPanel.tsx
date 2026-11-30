import React, { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  AlertTriangle,
  ArrowRight,
  Camera,
  CheckCircle2,
  FileText,
  FileUp,
  HelpCircle,
  Loader2,
  MessageSquareText,
  Mic,
  MicOff,
  Paperclip,
  RotateCcw,
  Send,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import { aiApi, peopleApi, vceApi } from '../../api/client';
import { useToast } from '../../context/ToastContext';
import { AIChatMessage, AIChatMode, useAIChat } from '../../context/AIChatContext';
import { Button } from '../common/Button';
import { Badge } from '../common/Badge';
import { Tabs } from '../common/Tabs';
import { EditableActionCard } from './EditableActionCard';
import { FormattedAIMessage } from './FormattedAIMessage';
import {
  canUseNativeSpeechRecognition,
  isNativeAndroidApp,
  setNativeSwipeRefreshEnabled,
  startNativeSpeechRecognition,
} from '../../utils/nativeBridge';

interface AISmartCopilotPanelProps {
  onClose?: () => void;
  compact?: boolean;
  variant?: 'floating' | 'page' | 'compact';
}

const SAMPLE_CHIPS = [
  {
    label: 'Income Cert Split (Gujlish)',
    mode: 'entry' as const,
    text: 'Rameshbhai Patel Income Certificate ₹50 mathi ₹20 cash aapya, ₹30 baki',
  },
  {
    label: 'Expense (UPI)',
    mode: 'entry' as const,
    text: 'Toner refill & A4 paper ₹450 paid via UPI Ref 4129901182',
  },
  {
    label: 'Udhar Summary (ગુજરાતી)',
    mode: 'query' as const,
    text: 'કોના કેટલા ઉધાર બાકી છે?',
  },
  {
    label: 'Rojmel & Wallets',
    mode: 'query' as const,
    text: "Show today's Rojmel summary and portal wallet balances",
  },
];

function formatMessageTime(iso: string): string {
  try {
    const d = new Date(iso);
    if (isNaN(d.getTime())) return '';
    return d.toLocaleTimeString('en-IN', { hour: '2-digit', minute: '2-digit', hour12: true });
  } catch {
    return '';
  }
}

function getModeLabel(mode: AIChatMode | 'entry' | 'query' | undefined): string {
  if (mode === 'query') return 'Discuss / Q&A';
  if (mode === 'entry') return 'Smart Entry';
  return 'Auto';
}

export const AISmartCopilotPanel: React.FC<AISmartCopilotPanelProps> = ({
  onClose,
  compact = false,
  variant,
}) => {
  const resolvedVariant = variant ?? (compact ? 'compact' : 'page');
  const isFloatingOrCompact = resolvedVariant === 'floating' || resolvedVariant === 'compact';

  const {
    mode,
    setMode,
    inputText,
    setInputText,
    attachments,
    addFiles,
    removeAttachment,
    voiceLang,
    setVoiceLang,
    messages,
    isAnalyzing,
    committingMessageId,
    sendMessage,
    updateMessageAction,
    setMessageAcknowledgeWarnings,
    clearMessageDrafts,
    commitMessageActions,
    startNewChat,
    registerComposerFocus,
  } = useAIChat();

  const [isDragging, setIsDragging] = useState(false);
  const [isListening, setIsListening] = useState(false);

  const fileInputRef = useRef<HTMLInputElement>(null);
  const cameraInputRef = useRef<HTMLInputElement>(null);
  const composerRef = useRef<HTMLTextAreaElement>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const scrollAreaRef = useRef<HTMLDivElement>(null);
  const recognitionRef = useRef<any>(null);

  const navigate = useNavigate();
  const toast = useToast();

  const { data: citizens = [] } = useQuery({
    queryKey: ['citizens'],
    queryFn: () => peopleApi.getAll(),
  });

  const { data: wallets = [] } = useQuery({
    queryKey: ['wallets'],
    queryFn: () => vceApi.getWallets(),
  });

  const { data: aiStatus } = useQuery({
    queryKey: ['ai-status'],
    queryFn: () => aiApi.getStatus(),
    staleTime: 60_000,
  });

  useEffect(() => {
    registerComposerFocus(() => {
      composerRef.current?.focus();
    });
    return () => {
      registerComposerFocus(null);
    };
  }, [registerComposerFocus]);

  useEffect(() => {
    return () => {
      if (recognitionRef.current) {
        try {
          recognitionRef.current.stop();
        } catch {
          // ignore cleanup errors
        }
      }
      if (isNativeAndroidApp() && resolvedVariant === 'page') {
        const dialogOpen = Boolean(document.querySelector('.modal-backdrop, .mobile-drawer-scrim.open, [role="dialog"], .ai-fab-sheet.open'));
        if (!dialogOpen) {
          setNativeSwipeRefreshEnabled(true);
        }
      }
    };
  }, [resolvedVariant]);

  // Smooth scroll to latest message or typing bubble
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [messages.length, isAnalyzing]);

  const handleScrollAreaScroll = () => {
    if (!isNativeAndroidApp() || resolvedVariant !== 'page') return;
    const el = scrollAreaRef.current;
    if (!el) return;
    const dialogOpen = Boolean(document.querySelector('.modal-backdrop, .mobile-drawer-scrim.open, [role="dialog"], .ai-fab-sheet.open'));
    if (dialogOpen) {
      setNativeSwipeRefreshEnabled(false);
      return;
    }
    setNativeSwipeRefreshEnabled(el.scrollTop <= 4);
  };

  const toggleVoiceDictation = () => {
    const SpeechRec = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SpeechRec) {
      if (canUseNativeSpeechRecognition()) {
        setIsListening(true);
        const started = startNativeSpeechRecognition(voiceLang, (transcript, error) => {
          setIsListening(false);
          if (transcript) {
            setInputText((prev) => (prev.trim() ? `${prev.trim()} ${transcript}` : transcript));
          } else if (error) {
            toast.error(error);
          }
        });
        if (!started) {
          setIsListening(false);
          toast.info('Voice dictation is unavailable on this device. Please type or attach a screenshot/PDF.');
        }
        return;
      }

      toast.info('Voice dictation is not supported in this browser/WebView. You can type in English, ગુજરાતી, or attach an image/PDF.');
      return;
    }

    if (isListening && recognitionRef.current) {
      recognitionRef.current.stop();
      setIsListening(false);
      return;
    }

    const recognition = new SpeechRec();
    recognition.lang = voiceLang;
    recognition.interimResults = false;
    recognition.continuous = false;

    recognition.onstart = () => setIsListening(true);
    recognition.onend = () => setIsListening(false);
    recognition.onerror = (event: any) => {
      setIsListening(false);
      if (event?.error && event.error !== 'aborted') {
        toast.error(`Voice input error: ${event.error}`);
      }
    };
    recognition.onresult = (event: any) => {
      const transcript = Array.from(event.results || [])
        .map((r: any) => r[0]?.transcript || '')
        .join(' ')
        .trim();
      if (transcript) {
        setInputText((prev) => (prev.trim() ? `${prev.trim()} ${transcript}` : transcript));
      }
    };

    recognitionRef.current = recognition;
    recognition.start();
  };

  const handlePaste = (e: React.ClipboardEvent) => {
    const items = e.clipboardData?.items;
    if (!items) return;
    const files: File[] = [];
    for (let i = 0; i < items.length; i += 1) {
      if (items[i].kind === 'file') {
        const f = items[i].getAsFile();
        if (f) files.push(f);
      }
    }
    if (files.length > 0) {
      e.preventDefault();
      addFiles(files);
      toast.info(`Attached ${files.length} image(s) from clipboard.`);
    }
  };

  const renderAssistantTurn = (msg: AIChatMessage) => {
    const editableActions = msg.editableActions ?? [];
    const selectedActions = editableActions.filter((a) => a.confirmed);
    const hasBlockingWarnings = selectedActions.some((a) =>
      a.warnings.some((w) => w.severity === 'error')
    );
    const isCommitting = committingMessageId === msg.id;

    return (
      <div key={msg.id} className="ai-chat-turn ai-chat-turn-assistant">
        <div className="ai-chat-bubble ai-chat-bubble-assistant">
          <div className="ai-chat-bubble-meta">
            <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
              <span className="ai-chat-sender">
                <Sparkles size={13} style={{ color: 'var(--accent-text)' }} />
                VCE AI Assistant
              </span>
              <Badge
                tone={msg.modeResolved === 'query' ? 'info' : 'accent'}
                shape="tag"
                style={{ fontSize: '0.68rem', padding: '1px 6px' }}
              >
                {getModeLabel(msg.modeResolved)}
              </Badge>
            </div>
            <span className="ai-chat-time font-tabular">{formatMessageTime(msg.timestamp)}</span>
          </div>

          {msg.error && (
            <div className="ai-chat-error-box" role="alert">
              <div style={{ display: 'flex', alignItems: 'flex-start', gap: '8px' }}>
                <AlertTriangle size={15} style={{ flexShrink: 0, marginTop: '2px' }} />
                <span style={{ fontSize: 'var(--text-small)' }}>{msg.error}</span>
              </div>
              {msg.retryPayload && (
                <div style={{ display: 'flex', justifyContent: 'flex-end', marginTop: '6px' }}>
                  <Button
                    type="button"
                    variant="secondary"
                    size="sm"
                    onClick={() =>
                      sendMessage({
                        text: msg.retryPayload!.text,
                        mode: msg.retryPayload!.mode,
                        skipUserEcho: true,
                      })
                    }
                  >
                    <RotateCcw size={13} /> Retry
                  </Button>
                </div>
              )}
            </div>
          )}

          {/* Grounded Q&A Answer */}
          {!msg.error && msg.modeResolved === 'query' && msg.queryResult && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
              {Object.keys(msg.queryResult.highlights || {}).length > 0 && (
                <div className="ai-chat-highlights">
                  {Object.entries(msg.queryResult.highlights).map(([k, v]) => (
                    <div key={k} className="ai-chat-highlight-chip">
                      <div className="ai-chat-highlight-label">{k}</div>
                      <div className="font-tabular ai-chat-highlight-val">{v}</div>
                    </div>
                  ))}
                </div>
              )}

              <FormattedAIMessage content={msg.queryResult.answer} />

              {msg.queryResult.entities.length > 0 && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                  <div style={{ fontSize: 'var(--text-caption)', color: 'var(--text-muted)', fontWeight: 600 }}>
                    Linked Records
                  </div>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
                    {msg.queryResult.entities.map((ent, idx) => (
                      <button
                        key={`${ent.entity_type}-${ent.id ?? idx}`}
                        type="button"
                        onClick={() => {
                          navigate(ent.route);
                          onClose?.();
                        }}
                        className="btn btn-secondary btn-sm"
                        style={{ fontSize: 'var(--text-caption)', minHeight: '30px', padding: '0 10px' }}
                      >
                        <span>{ent.label}</span>
                        {ent.amount_formatted && (
                          <strong className="font-tabular">{ent.amount_formatted}</strong>
                        )}
                        <ArrowRight size={12} />
                      </button>
                    ))}
                  </div>
                </div>
              )}

              <div className="ai-chat-tools-foot">
                Grounded via {msg.queryResult.tools_used.length} live ledger check(s)
              </div>
            </div>
          )}

          {/* Smart Entry Drafts & Human-in-the-Loop Action Cards */}
          {!msg.error && msg.modeResolved === 'entry' && msg.parseResult && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
              <div className="ai-chat-entry-summary">
                <div style={{ fontSize: 'var(--text-small)', lineHeight: 1.45 }}>
                  <strong>Preview:</strong> {msg.parseResult.summary}
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexShrink: 0 }}>
                  <Badge tone="accent" shape="tag">
                    {Math.round(msg.parseResult.confidence * 100)}% confidence
                  </Badge>
                  {editableActions.length > 0 && !msg.committedItems && (
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => clearMessageDrafts(msg.id)}
                      title="Discard proposed draft cards"
                    >
                      <Trash2 size={13} /> Clear
                    </Button>
                  )}
                </div>
              </div>

              {msg.parseResult.warnings
                .filter((w) => w.code === 'LLM_FALLBACK')
                .map((w, idx) => (
                  <div
                    key={`global-warn-${idx}`}
                    style={{
                      display: 'flex',
                      alignItems: 'center',
                      gap: '8px',
                      padding: '8px 10px',
                      borderRadius: 'var(--radius-sm)',
                      background: 'var(--warning-subtle)',
                      border: '1px solid var(--warning-border)',
                      color: 'var(--warning-text)',
                      fontSize: 'var(--text-small)',
                    }}
                  >
                    <AlertTriangle size={15} style={{ flexShrink: 0 }} />
                    <span>{w.message}</span>
                  </div>
                ))}

              {msg.parseResult.clarification_questions &&
                msg.parseResult.clarification_questions.length > 0 && (
                  <div
                    style={{
                      padding: '8px 10px',
                      borderRadius: 'var(--radius-sm)',
                      background: 'var(--info-subtle)',
                      border: '1px solid var(--info-border)',
                      color: 'var(--info-text)',
                      fontSize: 'var(--text-small)',
                      display: 'flex',
                      flexDirection: 'column',
                      gap: '4px',
                    }}
                  >
                    <strong>Clarification Needed:</strong>
                    {msg.parseResult.clarification_questions.map((q, idx) => (
                      <div key={idx}>• {q}</div>
                    ))}
                  </div>
                )}

              {msg.committedItems ? (
                <div
                  style={{
                    padding: '10px 12px',
                    borderRadius: 'var(--radius-md)',
                    background: 'var(--revenue-subtle)',
                    border: '1px solid var(--revenue-border)',
                    color: 'var(--revenue-text)',
                    display: 'flex',
                    flexDirection: 'column',
                    gap: '4px',
                  }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', gap: '6px', fontWeight: 700, fontSize: 'var(--text-small)' }}>
                    <CheckCircle2 size={16} /> Committed to Ledger
                  </div>
                  {msg.committedItems.map((m, idx) => (
                    <div key={idx} style={{ fontSize: 'var(--text-small)' }}>
                      • {m}
                    </div>
                  ))}
                </div>
              ) : editableActions.length === 0 ? (
                <div style={{ padding: '4px 2px', fontSize: 'var(--text-small)', color: 'var(--text-muted)' }}>
                  No ledger actions pending. Ask a follow-up question or enter citizen name, service, and amount.
                </div>
              ) : (
                <>
                  {editableActions.map((act, idx) => (
                    <EditableActionCard
                      key={act.action_id}
                      action={act}
                      index={idx}
                      citizens={citizens}
                      wallets={wallets}
                      onChange={(updated) => updateMessageAction(msg.id, updated)}
                    />
                  ))}

                  {hasBlockingWarnings && (
                    <label
                      style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: '8px',
                        padding: '8px 10px',
                        borderRadius: 'var(--radius-sm)',
                        background: 'var(--expense-subtle)',
                        border: '1px solid var(--expense-border)',
                        color: 'var(--expense-text)',
                        fontSize: 'var(--text-small)',
                        cursor: 'pointer',
                      }}
                    >
                      <input
                        type="checkbox"
                        checked={Boolean(msg.acknowledgeWarnings)}
                        onChange={(e) => setMessageAcknowledgeWarnings(msg.id, e.target.checked)}
                      />
                      <AlertTriangle size={15} style={{ flexShrink: 0 }} />
                      <span>I reviewed the duplicate / closed-day warnings above and want to proceed anyway.</span>
                    </label>
                  )}

                  <div style={{ display: 'flex', justifyContent: 'flex-end', gap: '8px', flexWrap: 'wrap' }}>
                    <Button
                      type="button"
                      variant="primary"
                      size="sm"
                      loading={isCommitting}
                      disabled={selectedActions.length === 0 || (hasBlockingWarnings && !msg.acknowledgeWarnings)}
                      onClick={() => commitMessageActions(msg.id)}
                    >
                      <CheckCircle2 size={15} /> Confirm &amp; Save ({selectedActions.length})
                    </Button>
                  </div>
                </>
              )}
            </div>
          )}
        </div>
      </div>
    );
  };

  const renderUserTurn = (msg: AIChatMessage) => (
    <div key={msg.id} className="ai-chat-turn ai-chat-turn-user">
      <div className="ai-chat-bubble ai-chat-bubble-user">
        <div className="ai-chat-bubble-meta">
          <Badge
            tone={msg.modeRequested === 'query' ? 'info' : msg.modeRequested === 'entry' ? 'accent' : 'neutral'}
            shape="tag"
            style={{ fontSize: '0.68rem', padding: '1px 6px' }}
          >
            {getModeLabel(msg.modeRequested)}
          </Badge>
          <span className="ai-chat-time font-tabular">{formatMessageTime(msg.timestamp)}</span>
        </div>

        <div className="font-gujarati" style={{ whiteSpace: 'pre-wrap', fontSize: 'var(--text-body)', lineHeight: 1.5 }}>
          {msg.text}
        </div>

        {msg.attachments && msg.attachments.length > 0 && (
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px', marginTop: '6px' }}>
            {msg.attachments.map((att, idx) => (
              <span key={`${att.name}-${idx}`} className="ai-chat-att-tag">
                <Paperclip size={11} />
                <span>{att.name}</span>
              </span>
            ))}
          </div>
        )}
      </div>
    </div>
  );

  return (
    <div
      className={`ai-chat-panel ai-chat-panel-${resolvedVariant}`}
      onPaste={handlePaste}
      onDragOver={(e) => {
        e.preventDefault();
        setIsDragging(true);
      }}
      onDragLeave={() => setIsDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setIsDragging(false);
        if (e.dataTransfer.files?.length) addFiles(e.dataTransfer.files);
      }}
    >
      {/* Mode Switcher + Status + New Chat Bar */}
      <div className="ai-chat-controls-bar">
        <div style={{ flex: '1 1 auto', minWidth: 0 }}>
          <Tabs
            ariaLabel="Smart Copilot mode"
            value={mode}
            onChange={setMode}
            options={[
              { value: 'auto', label: 'Auto', icon: <Sparkles size={13} /> },
              { value: 'entry', label: 'Smart Entry', icon: <FileUp size={13} /> },
              { value: 'query', label: 'Discuss / Q&A', icon: <MessageSquareText size={13} /> },
            ]}
          />
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexShrink: 0 }}>
          {aiStatus && (
            <Badge tone={aiStatus.multimodal_enabled ? 'revenue' : 'neutral'} shape="tag">
              {aiStatus.multimodal_enabled ? `${aiStatus.provider}` : 'Offline Engine'}
            </Badge>
          )}
          {messages.length > 0 && (
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={startNewChat}
              title="Start a fresh conversation"
              aria-label="New Chat"
            >
              <RotateCcw size={13} />
              <span>New Chat</span>
            </Button>
          )}
        </div>
      </div>

      {/* Scrollable Multi-Turn Message History */}
      <div
        ref={scrollAreaRef}
        onScroll={handleScrollAreaScroll}
        className={`ai-chat-messages ${isDragging ? 'is-dragging' : ''}`}
        role="log"
        aria-live="polite"
        aria-label="AI conversation history"
      >
        {messages.length === 0 ? (
          <div className="ai-chat-empty-state">
            <div className="ai-chat-welcome-icon" aria-hidden="true">
              <Sparkles size={20} />
            </div>
            <h4 className="ai-chat-welcome-title">
              Ask VCE AI Assistant or Draft Smart Entries
            </h4>
            <p className="ai-chat-welcome-sub font-gujarati">
              Discuss live Udhar balances, Rojmel tally &amp; portal wallets in English or ગુજરાતી — or drop UPI
              screenshots, bills &amp; AnyRoR slips for reviewed ledger entry.
            </p>

            <div className="ai-chat-starters">
              {SAMPLE_CHIPS.map((chip) => (
                <button
                  key={chip.label}
                  type="button"
                  className="ai-chat-starter-chip"
                  onClick={() => {
                    setMode(chip.mode);
                    sendMessage({ text: chip.text, mode: chip.mode });
                  }}
                >
                  <span className="ai-chat-starter-label">
                    {chip.mode === 'query' ? <HelpCircle size={12} /> : <FileText size={12} />}
                    {chip.label}
                  </span>
                  <span className="ai-chat-starter-text font-gujarati">{chip.text}</span>
                </button>
              ))}
            </div>
          </div>
        ) : (
          <div className="ai-chat-thread">
            {messages.map((msg) => (msg.role === 'user' ? renderUserTurn(msg) : renderAssistantTurn(msg)))}

            {isAnalyzing && (
              <div className="ai-chat-turn ai-chat-turn-assistant">
                <div className="ai-chat-bubble ai-chat-bubble-assistant ai-chat-typing-bubble">
                  <Loader2 size={14} className="animate-spin" style={{ color: 'var(--accent-text)' }} />
                  <span style={{ fontSize: 'var(--text-small)', color: 'var(--text-muted)' }}>
                    Checking ledger &amp; preparing response...
                  </span>
                </div>
              </div>
            )}
            <div ref={messagesEndRef} />
          </div>
        )}
      </div>

      {/* Sticky Bottom Composer */}
      <div className={`ai-chat-composer ${isDragging ? 'is-dragging' : ''}`}>
        {attachments.length > 0 && (
          <div className="ai-chat-attachments-row">
            {attachments.map((att) => (
              <div key={att.id} className="ai-chat-attachment-pill">
                {att.previewUrl && (
                  <img
                    src={att.previewUrl}
                    alt={att.file.name}
                    style={{ width: '24px', height: '24px', objectFit: 'cover', borderRadius: '4px' }}
                  />
                )}
                <span style={{ maxWidth: '130px', overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {att.file.name}
                </span>
                <button
                  type="button"
                  onClick={() => removeAttachment(att.id)}
                  aria-label={`Remove ${att.file.name}`}
                  style={{ background: 'none', border: 'none', cursor: 'pointer', color: 'var(--text-muted)', padding: 0, display: 'flex' }}
                >
                  <X size={13} />
                </button>
              </div>
            ))}
          </div>
        )}

        <div className="ai-chat-input-wrap">
          <textarea
            ref={composerRef}
            className="form-control ai-chat-textarea font-gujarati"
            rows={isFloatingOrCompact ? 2 : 2}
            placeholder={
              mode === 'query'
                ? 'Ask about Udhar, tokens, Rojmel cash, or wallets...'
                : 'Message in English, ગુજરાતી, or Hinglish — or attach UPI screenshot / PDF...'
            }
            value={inputText}
            onChange={(e) => setInputText(e.target.value)}
            onKeyDown={(e) => {
              if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
                e.preventDefault();
                sendMessage();
                return;
              }
              if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                // On desktop, Enter sends directly; on touch devices keep Enter as newline or send if not multiline
                if (window.innerWidth > 768) {
                  e.preventDefault();
                  sendMessage();
                }
              }
            }}
          />

          <Button
            type="button"
            variant="primary"
            size="sm"
            className="ai-chat-send-btn"
            loading={isAnalyzing}
            disabled={isAnalyzing || (!inputText.trim() && attachments.length === 0)}
            onClick={() => sendMessage()}
            aria-label={mode === 'query' ? 'Ask Ledger' : 'Send message'}
            title="Send (Enter / Ctrl+Enter)"
          >
            {isAnalyzing ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} />}
          </Button>
        </div>

        <div className="ai-chat-composer-toolbar">
          <div style={{ display: 'flex', alignItems: 'center', gap: '6px', flexWrap: 'wrap' }}>
            <input
              ref={fileInputRef}
              type="file"
              accept="image/*,application/pdf"
              multiple
              style={{ display: 'none' }}
              onChange={(e) => {
                if (e.target.files?.length) addFiles(e.target.files);
                e.target.value = '';
              }}
            />
            <input
              ref={cameraInputRef}
              type="file"
              accept="image/*"
              capture="environment"
              style={{ display: 'none' }}
              onChange={(e) => {
                if (e.target.files?.length) addFiles(e.target.files);
                e.target.value = '';
              }}
            />
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => fileInputRef.current?.click()}
              title="Upload Image or PDF"
            >
              <FileUp size={14} />
              {isFloatingOrCompact ? (
                <span>File</span>
              ) : (
                <>
                  <span className="desktop-only-inline">Image / PDF</span>
                  <span className="mobile-only-inline">File</span>
                </>
              )}
            </Button>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => cameraInputRef.current?.click()}
              title="Capture document photo"
            >
              <Camera size={14} />
              {isFloatingOrCompact ? (
                <span>Cam</span>
              ) : (
                <>
                  <span className="desktop-only-inline">Capture</span>
                  <span className="mobile-only-inline">Cam</span>
                </>
              )}
            </Button>
            <Button
              type="button"
              variant={isListening ? 'danger' : 'secondary'}
              size="sm"
              id="btn-ai-voice-dictate"
              onClick={toggleVoiceDictation}
              title={`Voice dictation (${voiceLang === 'gu-IN' ? 'Gujarati' : 'English India'})`}
            >
              {isListening ? <MicOff size={14} /> : <Mic size={14} />}
              <span>{isListening ? 'Listening...' : 'Voice'}</span>
            </Button>
            <button
              type="button"
              onClick={() => setVoiceLang((prev) => (prev === 'gu-IN' ? 'en-IN' : 'gu-IN'))}
              title="Toggle voice language (Gujarati / English)"
              className="ai-chat-lang-pill"
            >
              {voiceLang === 'gu-IN' ? 'ગુજ' : 'ENG'}
            </button>
          </div>

          {!isFloatingOrCompact && (
            <span className="desktop-only-inline" style={{ fontSize: 'var(--text-caption)', color: 'var(--text-subtle)' }}>
              Enter to send • Shift+Enter for new line
            </span>
          )}
        </div>
      </div>
    </div>
  );
};
