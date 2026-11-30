import React, { useEffect, useId, useRef, useState } from 'react';
import { Check, ChevronDown, Search, X } from 'lucide-react';
import clsx from 'clsx';

export interface ComboboxOption<T extends string | number> {
  value: T;
  label: string;
  sublabel?: string;
  keywords?: string;
}

interface ComboboxProps<T extends string | number> {
  label?: string;
  gujaratiLabel?: string;
  placeholder?: string;
  options: ComboboxOption<T>[];
  value: T | '';
  onChange: (value: T | '') => void;
  required?: boolean;
  disabled?: boolean;
  emptyText?: string;
  id?: string;
}

/**
 * Accessible searchable Combobox replacing long native <select> lists (Citizens / Services).
 */
export function Combobox<T extends string | number>({
  label,
  gujaratiLabel,
  placeholder = 'Search and select...',
  options,
  value,
  onChange,
  required,
  disabled,
  emptyText = 'No matching records found',
  id,
}: ComboboxProps<T>) {
  const autoId = useId();
  const inputId = id || autoId;
  const listboxId = `${inputId}-listbox`;
  const wrapRef = useRef<HTMLDivElement>(null);

  const selectedOption = options.find((o) => o.value === value);
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [activeIndex, setActiveIndex] = useState(0);

  const filtered = options.filter((opt) => {
    if (!query.trim()) return true;
    const q = query.toLowerCase();
    return (
      opt.label.toLowerCase().includes(q) ||
      (opt.sublabel && opt.sublabel.toLowerCase().includes(q)) ||
      (opt.keywords && opt.keywords.toLowerCase().includes(q))
    );
  });

  useEffect(() => {
    const onDocClick = (e: MouseEvent) => {
      if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', onDocClick);
    return () => document.removeEventListener('mousedown', onDocClick);
  }, []);

  useEffect(() => {
    setActiveIndex(0);
  }, [query, open]);

  const selectOption = (opt: ComboboxOption<T>) => {
    onChange(opt.value);
    setQuery('');
    setOpen(false);
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (!open && (e.key === 'ArrowDown' || e.key === 'Enter')) {
      e.preventDefault();
      setOpen(true);
      return;
    }
    if (!open) return;

    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActiveIndex((prev) => (filtered.length > 0 ? (prev + 1) % filtered.length : 0));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActiveIndex((prev) => (filtered.length > 0 ? (prev - 1 + filtered.length) % filtered.length : 0));
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (filtered[activeIndex]) selectOption(filtered[activeIndex]);
    } else if (e.key === 'Escape') {
      e.preventDefault();
      setOpen(false);
    }
  };

  return (
    <div className="form-group" ref={wrapRef}>
      {label && (
        <label className="form-label" htmlFor={inputId}>
          {label}{' '}
          {gujaratiLabel && (
            <span className="font-gujarati" style={{ color: 'var(--text-muted)', fontWeight: 400 }}>
              ({gujaratiLabel})
            </span>
          )}
          {required && ' *'}
        </label>
      )}

      <div className="combobox-wrap">
        <div style={{ position: 'relative', display: 'flex', alignItems: 'center' }}>
          <Search
            size={15}
            style={{
              position: 'absolute',
              left: '12px',
              color: 'var(--text-subtle)',
              pointerEvents: 'none',
            }}
          />
          <input
            id={inputId}
            type="text"
            role="combobox"
            aria-expanded={open}
            aria-controls={listboxId}
            aria-autocomplete="list"
            aria-activedescendant={open && filtered[activeIndex] ? `${listboxId}-opt-${activeIndex}` : undefined}
            className="form-control"
            disabled={disabled}
            placeholder={selectedOption ? selectedOption.label : placeholder}
            value={open ? query : selectedOption ? selectedOption.label : query}
            onFocus={() => setOpen(true)}
            onChange={(e) => {
              setQuery(e.target.value);
              if (!open) setOpen(true);
            }}
            onKeyDown={handleKeyDown}
            style={{ paddingLeft: '36px', paddingRight: '56px' }}
          />
          <div style={{ position: 'absolute', right: '6px', display: 'flex', alignItems: 'center', gap: '2px' }}>
            {value !== '' && !disabled && (
              <button
                type="button"
                aria-label="Clear selection"
                className="btn btn-ghost btn-icon"
                style={{ width: '28px', minWidth: '28px', height: '28px', minHeight: '28px' }}
                onClick={() => {
                  onChange('');
                  setQuery('');
                }}
              >
                <X size={13} />
              </button>
            )}
            <button
              type="button"
              aria-label="Toggle options"
              className="btn btn-ghost btn-icon"
              style={{ width: '28px', minWidth: '28px', height: '28px', minHeight: '28px' }}
              onClick={() => setOpen((o) => !o)}
              disabled={disabled}
            >
              <ChevronDown size={14} />
            </button>
          </div>
        </div>

        {/* Hidden required proxy for native form validation */}
        {required && (
          <input
            tabIndex={-1}
            aria-hidden="true"
            required
            value={value === '' ? '' : String(value)}
            onChange={() => {}}
            style={{ position: 'absolute', opacity: 0, width: 1, height: 1, pointerEvents: 'none' }}
          />
        )}

        {open && (
          <div id={listboxId} role="listbox" className="combobox-listbox">
            {filtered.length === 0 ? (
              <div style={{ padding: '12px', textAlign: 'center', fontSize: 'var(--text-small)', color: 'var(--text-muted)' }}>
                {emptyText}
              </div>
            ) : (
              filtered.map((opt, idx) => {
                const isSelected = opt.value === value;
                const isActive = idx === activeIndex;
                return (
                  <button
                    key={String(opt.value)}
                    id={`${listboxId}-opt-${idx}`}
                    type="button"
                    role="option"
                    aria-selected={isSelected}
                    className={clsx('combobox-option', isSelected && 'selected', isActive && 'active')}
                    onMouseEnter={() => setActiveIndex(idx)}
                    onClick={() => selectOption(opt)}
                  >
                    <div style={{ minWidth: 0 }}>
                      <div style={{ whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                        {opt.label}
                      </div>
                      {opt.sublabel && (
                        <div style={{ fontSize: 'var(--text-caption)', color: 'var(--text-muted)' }}>
                          {opt.sublabel}
                        </div>
                      )}
                    </div>
                    {isSelected && <Check size={14} style={{ flexShrink: 0 }} />}
                  </button>
                );
              })
            )}
          </div>
        )}
      </div>
    </div>
  );
}
