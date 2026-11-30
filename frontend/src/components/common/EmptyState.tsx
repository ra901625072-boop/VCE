import React from 'react';
import { Inbox } from 'lucide-react';
import { Button } from './Button';

export interface EmptyStateProps {
  title?: string;
  gujaratiTitle?: string;
  description?: string;
  icon?: React.ReactNode;
  actionText?: string;
  onAction?: () => void;
}

export const EmptyState: React.FC<EmptyStateProps> = ({
  title = 'No records found',
  gujaratiTitle,
  description = 'There are no entries recorded for the selected filters.',
  icon = <Inbox size={26} strokeWidth={1.75} />,
  actionText,
  onAction,
}) => {
  return (
    <div
      role="status"
      style={{
        display: 'flex',
        flexDirection: 'column',
        alignItems: 'center',
        justifyContent: 'center',
        padding: '40px 24px',
        textAlign: 'center',
        color: 'var(--text-muted)',
      }}
    >
      <div
        aria-hidden="true"
        style={{
          width: '48px',
          height: '48px',
          borderRadius: 'var(--radius-full)',
          backgroundColor: 'var(--bg-elevated)',
          border: '1px solid var(--border-subtle)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'center',
          marginBottom: '12px',
          color: 'var(--text-subtle)',
        }}
      >
        {icon}
      </div>

      <h4
        style={{
          margin: '0 0 4px',
          fontSize: 'var(--text-h3)',
          fontWeight: 600,
          color: 'var(--text-primary)',
        }}
      >
        {title}{' '}
        {gujaratiTitle && (
          <span className="font-gujarati" style={{ color: 'var(--text-muted)', fontWeight: 400 }}>
            ({gujaratiTitle})
          </span>
        )}
      </h4>

      {description && (
        <p style={{ margin: '0 0 16px', fontSize: 'var(--text-small)', color: 'var(--text-muted)', maxWidth: '42ch' }}>
          {description}
        </p>
      )}

      {actionText && onAction && (
        <Button variant="primary" size="sm" onClick={onAction}>
          {actionText}
        </Button>
      )}
    </div>
  );
};
