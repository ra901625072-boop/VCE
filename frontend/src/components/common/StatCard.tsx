import React from 'react';
import { formatINR } from '../../api/client';
import { Skeleton } from './Skeleton';

export interface StatCardProps {
  title: string;
  value?: number; // in paise
  formattedValue?: string;
  valueId?: string;
  pillLabel?: string;
  subtext?: React.ReactNode;
  footer?: React.ReactNode;
  icon?: React.ReactNode;
  tone?: 'revenue' | 'expense' | 'pending' | 'accent' | 'neutral';
  loading?: boolean;
  valueColor?: 'semantic' | 'default';
}

export const StatCard: React.FC<StatCardProps> = ({
  title,
  value = 0,
  formattedValue,
  valueId,
  pillLabel,
  subtext,
  footer,
  icon,
  tone = 'neutral',
  loading = false,
  valueColor = 'default',
}) => {
  const semanticColorMap = {
    revenue: 'var(--revenue-text)',
    expense: 'var(--expense-text)',
    pending: 'var(--warning-text)',
    accent: 'var(--accent-text)',
    neutral: 'var(--text-primary)',
  }[tone];

  const pillClassMap = {
    revenue: 'revenue',
    expense: 'expense',
    pending: 'pending',
    accent: 'profit',
    neutral: '',
  }[tone];

  return (
    <div className="stat-card">
      <div className="stat-card-header">
        <span className="stat-label">{title}</span>
        {pillLabel ? (
          <span className={`stat-pill ${pillClassMap}`}>{pillLabel}</span>
        ) : (
          icon && <div style={{ color: semanticColorMap }}>{icon}</div>
        )}
      </div>

      {loading ? (
        <Skeleton width="65%" height="28px" variant="rounded" style={{ marginTop: '4px', marginBottom: '4px' }} />
      ) : (
        <span
          id={valueId}
          className="stat-value font-tabular"
          style={{ color: valueColor === 'semantic' ? semanticColorMap : 'var(--text-primary)' }}
        >
          {formattedValue ?? formatINR(value)}
        </span>
      )}

      {footer ?? (subtext && <span className="stat-subtext">{subtext}</span>)}
    </div>
  );
};
