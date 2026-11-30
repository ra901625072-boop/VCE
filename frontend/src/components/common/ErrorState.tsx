import React from 'react';
import { AlertCircle, RefreshCw } from 'lucide-react';
import { Button } from './Button';

export interface ErrorStateProps {
  title?: string;
  message?: string;
  onRetry?: () => void;
  retrying?: boolean;
}

export const ErrorState: React.FC<ErrorStateProps> = ({
  title = 'Could not load records',
  message = 'Check your connection to the local server and try again.',
  onRetry,
  retrying = false,
}) => {
  return (
    <div
      role="alert"
      style={{
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '36px 24px',
        textAlign: 'center',
        backgroundColor: 'var(--bg-surface)',
        border: '1px solid var(--expense-border)',
        borderRadius: 'var(--radius-md)',
      }}
    >
      <div
        aria-hidden="true"
        style={{
          width: '44px',
          height: '44px',
          borderRadius: 'var(--radius-full)',
          backgroundColor: 'var(--expense-subtle)',
          border: '1px solid var(--expense-border)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          color: 'var(--expense-text)',
          marginBottom: '12px',
        }}
      >
        <AlertCircle size={20} strokeWidth={1.75} />
      </div>
      <h4 style={{ margin: '0 0 4px', fontSize: 'var(--text-h3)', fontWeight: 600, color: 'var(--text-primary)' }}>
        {title}
      </h4>
      <p style={{ margin: '0 0 16px', fontSize: 'var(--text-small)', color: 'var(--text-muted)', maxWidth: '48ch' }}>
        {message}
      </p>
      {onRetry && (
        <Button
          variant="secondary"
          size="sm"
          loading={retrying}
          icon={<RefreshCw size={14} strokeWidth={2} />}
          onClick={onRetry}
        >
          Retry
        </Button>
      )}
    </div>
  );
};
