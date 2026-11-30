import React from 'react';
import { Modal } from '../common/Modal';
import { AISmartCopilotPanel } from './AISmartCopilotPanel';

interface AICopilotModalProps {
  isOpen: boolean;
  onClose: () => void;
}

export const AICopilotModal: React.FC<AICopilotModalProps> = ({ isOpen, onClose }) => {
  return (
    <Modal
      isOpen={isOpen}
      onClose={onClose}
      title="VCE Smart Copilot (AI Entry & Ledger Ask)"
      subtitle="Multimodal Gujarati/English transaction parser & real-time ledger Q&A with confirmation gate"
      size="xl"
      id="ai-copilot-modal"
    >
      <AISmartCopilotPanel onClose={onClose} />
    </Modal>
  );
};

export default AICopilotModal;
