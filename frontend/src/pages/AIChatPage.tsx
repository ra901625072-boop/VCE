import React, { useEffect } from 'react';
import { Sparkles, ShieldCheck } from 'lucide-react';
import { AISmartCopilotPanel } from '../components/ai/AISmartCopilotPanel';
import { VceLogo } from '../components/common/VceLogo';
import { useAIChat } from '../context/AIChatContext';

export const AIChatPage: React.FC = () => {
  const { focusComposer } = useAIChat();

  useEffect(() => {
    focusComposer();
  }, [focusComposer]);

  return (
    <section className="ai-chat-page card" aria-label="VCE AI Assistant Workspace">
      <div className="ai-chat-page-banner">
        <div style={{ display: 'flex', alignItems: 'center', gap: '10px', minWidth: 0 }}>
          <div className="ai-chat-page-logo" aria-hidden="true">
            <VceLogo height={17} />
          </div>
          <div style={{ minWidth: 0 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px', flexWrap: 'wrap' }}>
              <h2 className="ai-chat-page-title font-gujarati">
                VCE AI Assistant • AI સહાયક
              </h2>
              <span className="ai-chat-page-pill">
                <Sparkles size={12} /> Conversational Copilot
              </span>
            </div>
            <p className="ai-chat-page-sub">
              Discuss live Udhar, Rojmel &amp; wallet metrics or upload UPI slips &amp; AnyRoR docs for reviewed ledger entry
            </p>
          </div>
        </div>

        <div className="ai-chat-page-guard desktop-only-flex" title="All ledger writes require explicit operator review & confirmation">
          <ShieldCheck size={14} style={{ color: 'var(--revenue-text)' }} />
          <span>Human-in-the-Loop Safe</span>
        </div>
      </div>

      <div className="ai-chat-page-body">
        <AISmartCopilotPanel variant="page" />
      </div>
    </section>
  );
};

export default AIChatPage;
