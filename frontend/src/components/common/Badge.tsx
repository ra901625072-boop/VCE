import React from 'react';
import clsx from 'clsx';

export type BadgeTone =
  | 'accent'
  | 'revenue'
  | 'expense'
  | 'warning'
  | 'pending'
  | 'info'
  | 'purple'
  | 'neutral';

export interface BadgeProps {
  children: React.ReactNode;
  tone?: BadgeTone;
  variant?: 'subtle' | 'solid';
  shape?: 'pill' | 'tag';
  dot?: boolean;
  className?: string;
  style?: React.CSSProperties;
}

export const Badge: React.FC<BadgeProps> = ({
  children,
  tone = 'neutral',
  variant = 'subtle',
  shape = 'pill',
  dot = false,
  className,
  style,
}) => {
  const resolvedTone = tone === 'pending' ? 'warning' : tone;

  const toneStyles: Record<string, React.CSSProperties> = {
    accent: {
      backgroundColor: variant === 'solid' ? 'var(--accent-solid)' : 'var(--accent-subtle)',
      color: variant === 'solid' ? 'var(--text-on-accent)' : 'var(--accent-text)',
      borderColor: 'var(--accent-border)',
    },
    revenue: {
      backgroundColor: variant === 'solid' ? 'var(--revenue-solid)' : 'var(--revenue-subtle)',
      color: variant === 'solid' ? 'var(--text-on-accent)' : 'var(--revenue-text)',
      borderColor: 'var(--revenue-border)',
    },
    expense: {
      backgroundColor: variant === 'solid' ? 'var(--expense-solid)' : 'var(--expense-subtle)',
      color: variant === 'solid' ? 'var(--text-on-accent)' : 'var(--expense-text)',
      borderColor: 'var(--expense-border)',
    },
    warning: {
      backgroundColor: variant === 'solid' ? 'var(--warning-solid)' : 'var(--warning-subtle)',
      color: variant === 'solid' ? 'var(--text-on-accent)' : 'var(--warning-text)',
      borderColor: 'var(--warning-border)',
    },
    info: {
      backgroundColor: variant === 'solid' ? 'var(--info-solid)' : 'var(--info-subtle)',
      color: variant === 'solid' ? 'var(--text-on-accent)' : 'var(--info-text)',
      borderColor: 'var(--info-border)',
    },
    purple: {
      backgroundColor: variant === 'solid' ? 'var(--purple)' : 'var(--purple-bg)',
      color: variant === 'solid' ? '#ffffff' : 'var(--text-secondary)',
      borderColor: 'var(--border-default)',
    },
    neutral: {
      backgroundColor: 'var(--bg-elevated)',
      color: 'var(--text-secondary)',
      borderColor: 'var(--border-default)',
    },
  };

  return (
    <span
      className={clsx('badge', className)}
      style={{
        display: 'inline-flex',
        alignItems: 'center',
        gap: '6px',
        padding: shape === 'tag' ? '2px 8px' : '2px 10px',
        borderRadius: shape === 'tag' ? 'var(--radius-xs)' : 'var(--radius-full)',
        fontSize: 'var(--text-label)',
        fontWeight: 600,
        border: '1px solid transparent',
        lineHeight: 1.35,
        whiteSpace: 'nowrap',
        ...toneStyles[resolvedTone],
        ...style,
      }}
    >
      {dot && (
        <span
          aria-hidden="true"
          style={{
            width: '6px',
            height: '6px',
            borderRadius: '50%',
            backgroundColor: 'currentColor',
            flexShrink: 0,
          }}
        />
      )}
      {children}
    </span>
  );
};
