import React from 'react';
import clsx from 'clsx';

export interface TabOption<T extends string> {
  value: T;
  label: string;
  icon?: React.ReactNode;
  badge?: string | number;
}

export interface TabsProps<T extends string> {
  value: T;
  onChange: (value: T) => void;
  options: TabOption<T>[];
  ariaLabel: string;
  className?: string;
}

export function Tabs<T extends string>({ value, onChange, options, ariaLabel, className }: TabsProps<T>) {
  const handleKeyDown = (e: React.KeyboardEvent, idx: number) => {
    if (e.key === 'ArrowRight') {
      e.preventDefault();
      onChange(options[(idx + 1) % options.length].value);
    } else if (e.key === 'ArrowLeft') {
      e.preventDefault();
      onChange(options[(idx - 1 + options.length) % options.length].value);
    }
  };

  return (
    <div role="tablist" aria-label={ariaLabel} className={clsx('segmented-control', className)}>
      {options.map((opt, idx) => {
        const selected = opt.value === value;
        return (
          <button
            key={opt.value}
            type="button"
            role="tab"
            aria-selected={selected}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(opt.value)}
            onKeyDown={(e) => handleKeyDown(e, idx)}
            className={clsx('segmented-tab', selected && 'active')}
          >
            {opt.icon}
            <span>{opt.label}</span>
            {opt.badge !== undefined && (
              <span className="font-tabular" style={{ fontSize: 'var(--text-caption)', opacity: 0.8 }}>
                {opt.badge}
              </span>
            )}
          </button>
        );
      })}
    </div>
  );
}
