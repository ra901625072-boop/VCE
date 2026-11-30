import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { aiApi } from '../api/client';
import { AIParseResponse, AIProposedAction, AIQueryResult } from '../types';
import { useToast } from './ToastContext';
import { triggerNativeHaptic } from '../utils/nativeBridge';

export type AIChatMode = 'auto' | 'entry' | 'query';
export type AIVoiceLang = 'gu-IN' | 'en-IN';

export interface AttachedFile {
  id: string;
  file: File;
  previewUrl?: string;
}

export interface ChatAttachmentMeta {
  name: string;
  type: string;
  size: number;
}

export interface AIChatMessage {
  id: string;
  role: 'user' | 'assistant';
  text: string;
  timestamp: string;
  modeRequested: AIChatMode;
  modeResolved?: 'entry' | 'query';
  attachments?: ChatAttachmentMeta[];
  queryResult?: AIQueryResult | null;
  parseResult?: AIParseResponse | null;
  editableActions?: AIProposedAction[];
  acknowledgeWarnings?: boolean;
  committedItems?: string[] | null;
  error?: string;
  retryPayload?: {
    text: string;
    mode: AIChatMode;
  };
}

interface PersistedChatState {
  messages: AIChatMessage[];
  mode: AIChatMode;
  voiceLang: AIVoiceLang;
}

const STORAGE_KEY = 'vce_ai_chat_session_v1';

function loadPersistedState(): PersistedChatState {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    if (!raw) {
      return { messages: [], mode: 'auto', voiceLang: 'gu-IN' };
    }
    const parsed = JSON.parse(raw) as Partial<PersistedChatState>;
    return {
      messages: Array.isArray(parsed.messages) ? parsed.messages.slice(-40) : [],
      mode: parsed.mode === 'entry' || parsed.mode === 'query' || parsed.mode === 'auto' ? parsed.mode : 'auto',
      voiceLang: parsed.voiceLang === 'en-IN' ? 'en-IN' : 'gu-IN',
    };
  } catch {
    return { messages: [], mode: 'auto', voiceLang: 'gu-IN' };
  }
}

interface AIChatContextValue {
  isFloatingOpen: boolean;
  setIsFloatingOpen: React.Dispatch<React.SetStateAction<boolean>>;
  openFloating: () => void;
  closeFloating: () => void;
  toggleFloating: () => void;

  mode: AIChatMode;
  setMode: (m: AIChatMode) => void;
  inputText: string;
  setInputText: React.Dispatch<React.SetStateAction<string>>;
  attachments: AttachedFile[];
  addFiles: (fileList: FileList | File[]) => void;
  removeAttachment: (id: string) => void;
  clearAttachments: () => void;
  voiceLang: AIVoiceLang;
  setVoiceLang: React.Dispatch<React.SetStateAction<AIVoiceLang>>;

  messages: AIChatMessage[];
  isAnalyzing: boolean;
  committingMessageId: string | null;

  sendMessage: (override?: { text?: string; mode?: AIChatMode; skipUserEcho?: boolean }) => Promise<void>;
  updateMessageAction: (messageId: string, updated: AIProposedAction) => void;
  setMessageAcknowledgeWarnings: (messageId: string, ack: boolean) => void;
  clearMessageDrafts: (messageId: string) => void;
  commitMessageActions: (messageId: string) => Promise<void>;
  startNewChat: () => void;

  registerComposerFocus: (fn: (() => void) | null) => void;
  focusComposer: () => void;
}

const AIChatContext = createContext<AIChatContextValue | undefined>(undefined);

function createId(prefix: string): string {
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 7)}`;
}

export const AIChatProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const initial = useRef<PersistedChatState | null>(null);
  if (initial.current === null) {
    initial.current = loadPersistedState();
  }

  const [isFloatingOpen, setIsFloatingOpen] = useState(false);
  const [mode, setMode] = useState<AIChatMode>(initial.current.mode);
  const [inputText, setInputText] = useState('');
  const [attachments, setAttachments] = useState<AttachedFile[]>([]);
  const [voiceLang, setVoiceLang] = useState<AIVoiceLang>(initial.current.voiceLang);
  const [messages, setMessages] = useState<AIChatMessage[]>(initial.current.messages);
  const [isAnalyzing, setIsAnalyzing] = useState(false);
  const [committingMessageId, setCommittingMessageId] = useState<string | null>(null);

  const attachmentsRef = useRef<AttachedFile[]>([]);
  const composerFocusRef = useRef<(() => void) | null>(null);

  const queryClient = useQueryClient();
  const toast = useToast();

  useEffect(() => {
    attachmentsRef.current = attachments;
  }, [attachments]);

  useEffect(() => {
    return () => {
      attachmentsRef.current.forEach((a) => {
        if (a.previewUrl) URL.revokeObjectURL(a.previewUrl);
      });
    };
  }, []);

  useEffect(() => {
    try {
      const payload: PersistedChatState = {
        messages: messages.slice(-40),
        mode,
        voiceLang,
      };
      sessionStorage.setItem(STORAGE_KEY, JSON.stringify(payload));
    } catch {
      // Ignore storage quota errors gracefully
    }
  }, [messages, mode, voiceLang]);

  const openFloating = useCallback(() => setIsFloatingOpen(true), []);
  const closeFloating = useCallback(() => setIsFloatingOpen(false), []);
  const toggleFloating = useCallback(() => setIsFloatingOpen((prev) => !prev), []);

  const addFiles = useCallback((fileList: FileList | File[]) => {
    const incoming = Array.from(fileList);
    const mapped: AttachedFile[] = incoming.map((file) => ({
      id: `${file.name}-${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      file,
      previewUrl: file.type.startsWith('image/') ? URL.createObjectURL(file) : undefined,
    }));
    setAttachments((prev) => [...prev, ...mapped].slice(0, 5));
  }, []);

  const removeAttachment = useCallback((id: string) => {
    setAttachments((prev) => {
      const target = prev.find((a) => a.id === id);
      if (target?.previewUrl) URL.revokeObjectURL(target.previewUrl);
      return prev.filter((a) => a.id !== id);
    });
  }, []);

  const clearAttachments = useCallback(() => {
    setAttachments((prev) => {
      prev.forEach((a) => {
        if (a.previewUrl) URL.revokeObjectURL(a.previewUrl);
      });
      return [];
    });
  }, []);

  const sendMessage = useCallback(
    async (override?: { text?: string; mode?: AIChatMode; skipUserEcho?: boolean }) => {
      if (isAnalyzing) return;

      const targetText = (override?.text ?? inputText).trim();
      const targetMode = override?.mode ?? mode;
      const activeAttachments = override?.text !== undefined && override.skipUserEcho ? [] : attachmentsRef.current;

      if (!targetText && activeAttachments.length === 0) {
        toast.error('Enter a transaction, question, or attach a screenshot/PDF.');
        return;
      }

      const attachmentMeta: ChatAttachmentMeta[] = activeAttachments.map((a) => ({
        name: a.file.name,
        type: a.file.type,
        size: a.file.size,
      }));

      if (!override?.skipUserEcho) {
        const userMessage: AIChatMessage = {
          id: createId('usr'),
          role: 'user',
          text: targetText || 'Analyze attached document(s)',
          timestamp: new Date().toISOString(),
          modeRequested: targetMode,
          attachments: attachmentMeta.length > 0 ? attachmentMeta : undefined,
        };
        setMessages((prev) => [...prev, userMessage]);
      }

      // Snapshot files before clearing composer state
      const filesToUpload = activeAttachments.map((a) => a.file);
      if (override?.text === undefined) {
        setInputText('');
      }
      if (filesToUpload.length > 0) {
        clearAttachments();
      }

      setIsAnalyzing(true);
      try {
        if (targetMode === 'query' && filesToUpload.length === 0) {
          const qRes = await aiApi.ask(targetText);
          const aiMessage: AIChatMessage = {
            id: createId('ai'),
            role: 'assistant',
            text: qRes.answer,
            timestamp: new Date().toISOString(),
            modeRequested: targetMode,
            modeResolved: 'query',
            queryResult: qRes,
          };
          setMessages((prev) => [...prev, aiMessage]);
          return;
        }

        const fd = new FormData();
        fd.append('text', targetText);
        fd.append('mode', targetMode);
        filesToUpload.forEach((file) => fd.append('images', file));
        const pRes = await aiApi.parseInput(fd);

        if (pRes.mode_resolved === 'query' && pRes.query_result) {
          const aiMessage: AIChatMessage = {
            id: createId('ai'),
            role: 'assistant',
            text: pRes.query_result.answer,
            timestamp: new Date().toISOString(),
            modeRequested: targetMode,
            modeResolved: 'query',
            parseResult: pRes,
            queryResult: pRes.query_result,
          };
          setMessages((prev) => [...prev, aiMessage]);
        } else {
          const editableActions = pRes.actions.map((a) => ({ ...a, confirmed: true }));
          const aiMessage: AIChatMessage = {
            id: createId('ai'),
            role: 'assistant',
            text: pRes.summary,
            timestamp: new Date().toISOString(),
            modeRequested: targetMode,
            modeResolved: 'entry',
            parseResult: pRes,
            editableActions,
            acknowledgeWarnings: false,
            committedItems: null,
          };
          setMessages((prev) => [...prev, aiMessage]);
        }
      } catch (err: any) {
        const msg = err?.message || 'Failed to analyze input';
        toast.error(msg);
        const errorMessage: AIChatMessage = {
          id: createId('err'),
          role: 'assistant',
          text: msg,
          timestamp: new Date().toISOString(),
          modeRequested: targetMode,
          modeResolved: targetMode === 'query' ? 'query' : 'entry',
          error: msg,
          retryPayload: filesToUpload.length === 0 ? { text: targetText, mode: targetMode } : undefined,
        };
        setMessages((prev) => [...prev, errorMessage]);
      } finally {
        setIsAnalyzing(false);
      }
    },
    [clearAttachments, inputText, isAnalyzing, mode, toast]
  );

  const updateMessageAction = useCallback((messageId: string, updated: AIProposedAction) => {
    setMessages((prev) =>
      prev.map((m) => {
        if (m.id !== messageId || !m.editableActions) return m;
        return {
          ...m,
          editableActions: m.editableActions.map((act) =>
            act.action_id === updated.action_id ? updated : act
          ),
        };
      })
    );
  }, []);

  const setMessageAcknowledgeWarnings = useCallback((messageId: string, ack: boolean) => {
    setMessages((prev) =>
      prev.map((m) => (m.id === messageId ? { ...m, acknowledgeWarnings: ack } : m))
    );
  }, []);

  const clearMessageDrafts = useCallback((messageId: string) => {
    setMessages((prev) =>
      prev.map((m) =>
        m.id === messageId
          ? {
              ...m,
              editableActions: [],
              parseResult: m.parseResult ? { ...m.parseResult, actions: [] } : null,
            }
          : m
      )
    );
  }, []);

  const commitMessageActions = useCallback(
    async (messageId: string) => {
      const targetMsg = messages.find((m) => m.id === messageId);
      if (!targetMsg || !targetMsg.editableActions) return;

      const selected = targetMsg.editableActions.filter((a) => a.confirmed);
      if (selected.length === 0) {
        toast.error('Select at least one action card to commit.');
        return;
      }

      triggerNativeHaptic(12);
      setCommittingMessageId(messageId);
      try {
        const res = await aiApi.commit({
          confirm_commit: true,
          acknowledge_warnings: Boolean(targetMsg.acknowledgeWarnings),
          actions: selected,
        });
        const msgs = res.items.map((item) => item.message);
        toast.success(`Saved ${res.committed_count} ledger entry(s) via Smart Copilot.`);

        queryClient.invalidateQueries({ queryKey: ['work'] });
        queryClient.invalidateQueries({ queryKey: ['citizens'] });
        queryClient.invalidateQueries({ queryKey: ['transactions'] });
        queryClient.invalidateQueries({ queryKey: ['dashboard'] });
        queryClient.invalidateQueries({ queryKey: ['rojmel'] });
        queryClient.invalidateQueries({ queryKey: ['wallets'] });
        queryClient.invalidateQueries({ queryKey: ['expenses'] });
        queryClient.invalidateQueries({ queryKey: ['dept-orders'] });
        queryClient.invalidateQueries({ queryKey: ['remittances'] });

        setMessages((prev) =>
          prev.map((m) =>
            m.id === messageId
              ? {
                  ...m,
                  committedItems: msgs,
                  editableActions: [],
                }
              : m
          )
        );
      } catch (err: any) {
        toast.error(err?.message || 'Failed to commit actions');
      } finally {
        setCommittingMessageId(null);
      }
    },
    [messages, queryClient, toast]
  );

  const startNewChat = useCallback(() => {
    setMessages([]);
    setInputText('');
    clearAttachments();
    try {
      sessionStorage.removeItem(STORAGE_KEY);
    } catch {
      // ignore
    }
  }, [clearAttachments]);

  const registerComposerFocus = useCallback((fn: (() => void) | null) => {
    composerFocusRef.current = fn;
  }, []);

  const focusComposer = useCallback(() => {
    window.setTimeout(() => {
      composerFocusRef.current?.();
    }, 30);
  }, []);

  return (
    <AIChatContext.Provider
      value={{
        isFloatingOpen,
        setIsFloatingOpen,
        openFloating,
        closeFloating,
        toggleFloating,
        mode,
        setMode,
        inputText,
        setInputText,
        attachments,
        addFiles,
        removeAttachment,
        clearAttachments,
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
        focusComposer,
      }}
    >
      {children}
    </AIChatContext.Provider>
  );
};

export function useAIChat(): AIChatContextValue {
  const ctx = useContext(AIChatContext);
  if (!ctx) {
    throw new Error('useAIChat must be used within AIChatProvider');
  }
  return ctx;
}
