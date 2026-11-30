import React, { useEffect, useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  LayoutDashboard,
  FileText,
  Users,
  BookOpen,
  Receipt,
  BarChart3,
  Settings,
  Plus,
  Search,
  Sun,
  Moon,
  SlidersHorizontal,
  Sparkles,
} from 'lucide-react';
import { Modal } from './Modal';
import { peopleApi, workApi, formatINR } from '../../api/client';
import { useTheme } from '../../context/ThemeContext';

interface CommandPaletteProps {
  isOpen: boolean;
  onClose: () => void;
  onOpenQuickEntry: () => void;
  onOpenAICopilot?: () => void;
}

interface CommandItem {
  id: string;
  group: 'Actions' | 'Navigate' | 'Citizens' | 'Tokens';
  label: string;
  meta?: string;
  shortcut?: string;
  icon: React.ReactNode;
  run: () => void;
}

export const CommandPalette: React.FC<CommandPaletteProps> = ({ isOpen, onClose, onOpenQuickEntry, onOpenAICopilot }) => {
  const [query, setQuery] = useState('');
  const [activeIdx, setActiveIdx] = useState(0);
  const navigate = useNavigate();
  const { theme, toggleTheme, density, toggleDensity } = useTheme();

  const { data: citizens = [] } = useQuery({
    queryKey: ['citizens'],
    queryFn: () => peopleApi.getAll(),
    enabled: isOpen,
    staleTime: 60_000,
  });

  const { data: workItems = [] } = useQuery({
    queryKey: ['work'],
    queryFn: () => workApi.getAll(),
    enabled: isOpen,
    staleTime: 60_000,
  });

  useEffect(() => {
    if (isOpen) {
      setQuery('');
      setActiveIdx(0);
    }
  }, [isOpen]);

  const items = useMemo<CommandItem[]>(() => {
    const q = query.trim().toLowerCase();

    const actions: CommandItem[] = [
      ...(onOpenAICopilot
        ? [
            {
              id: 'act-ai-copilot',
              group: 'Actions' as const,
              label: 'Toggle Floating AI Chat & Copilot',
              shortcut: 'Ctrl+Shift+A',
              icon: <Sparkles size={15} />,
              run: () => {
                onClose();
                onOpenAICopilot();
              },
            },
          ]
        : []),
      {
        id: 'act-quick-entry',
        group: 'Actions',
        label: 'New Quick Entry (Token / Receipt / Expense)',
        shortcut: '?',
        icon: <Plus size={15} />,
        run: () => {
          onClose();
          onOpenQuickEntry();
        },
      },
      {
        id: 'act-theme',
        group: 'Actions',
        label: `Switch to ${theme === 'dark' ? 'Light' : 'Dark'} Mode`,
        icon: theme === 'dark' ? <Sun size={15} /> : <Moon size={15} />,
        run: () => {
          toggleTheme();
          onClose();
        },
      },
      {
        id: 'act-density',
        group: 'Actions',
        label: `Switch to ${density === 'comfortable' ? 'Compact' : 'Comfortable'} Table Density`,
        icon: <SlidersHorizontal size={15} />,
        run: () => {
          toggleDensity();
          onClose();
        },
      },
    ];

    const routes: CommandItem[] = [
      { id: 'nav-dash', group: 'Navigate', label: 'Dashboard', meta: 'Overview & KPIs', shortcut: 'G D', icon: <LayoutDashboard size={15} />, run: () => { navigate('/dashboard'); onClose(); } },
      { id: 'nav-work', group: 'Navigate', label: 'Applications & Services', meta: 'Token ledger', shortcut: 'G W', icon: <FileText size={15} />, run: () => { navigate('/work'); onClose(); } },
      { id: 'nav-cit', group: 'Navigate', label: 'Citizens & Khata', meta: 'Udhar & directory', shortcut: 'G C', icon: <Users size={15} />, run: () => { navigate('/citizens'); onClose(); } },
      { id: 'nav-roj', group: 'Navigate', label: 'Daily Rojmel', meta: 'Cash & bank tally', shortcut: 'G R', icon: <BookOpen size={15} />, run: () => { navigate('/rojmel'); onClose(); } },
      { id: 'nav-tx', group: 'Navigate', label: 'Transactions Journal', meta: 'Receipts & expenses', shortcut: 'G T', icon: <Receipt size={15} />, run: () => { navigate('/transactions'); onClose(); } },
      { id: 'nav-rep', group: 'Navigate', label: 'Reports & Audit', meta: 'CSV & Print PDF', shortcut: 'G A', icon: <BarChart3 size={15} />, run: () => { navigate('/reports'); onClose(); } },
      { id: 'nav-set', group: 'Navigate', label: 'Center Settings', meta: 'Profile, wallets, categories', shortcut: 'G S', icon: <Settings size={15} />, run: () => { navigate('/settings'); onClose(); } },
      { id: 'nav-ai-chat', group: 'Navigate', label: 'AI Chat & Copilot', meta: 'Discuss ledger & smart entries', shortcut: 'G I', icon: <Sparkles size={15} />, run: () => { navigate('/ai-chat'); onClose(); } },
    ];

    const citizenMatches: CommandItem[] = q
      ? citizens
          .filter(
            (c) =>
              c.name.toLowerCase().includes(q) ||
              (c.phone && c.phone.includes(q)) ||
              (c.village && c.village.toLowerCase().includes(q)) ||
              (c.khata_no && c.khata_no.toLowerCase().includes(q))
          )
          .slice(0, 5)
          .map((c) => ({
            id: `cit-${c.id}`,
            group: 'Citizens',
            label: c.name,
            meta: [c.village, c.phone, c.total_pending ? `Udhar ${formatINR(c.total_pending)}` : ''].filter(Boolean).join(' • '),
            icon: <Users size={15} />,
            run: () => {
              navigate('/citizens');
              onClose();
            },
          }))
      : [];

    const tokenMatches: CommandItem[] = q
      ? workItems
          .filter((w) => {
            const tk = (w.token_no || w.token_number || `TK-${w.id}`).toLowerCase();
            return tk.includes(q) || w.title.toLowerCase().includes(q) || (w.person_name || '').toLowerCase().includes(q);
          })
          .slice(0, 5)
          .map((w) => ({
            id: `tk-${w.id}`,
            group: 'Tokens',
            label: `${w.token_no || w.token_number || `TK-${w.id}`} — ${w.title}`,
            meta: `${w.person_name || 'Citizen'} • ${w.status}`,
            icon: <FileText size={15} />,
            run: () => {
              navigate('/work');
              onClose();
            },
          }))
      : [];

    const staticFiltered = [...actions, ...routes].filter(
      (item) => !q || item.label.toLowerCase().includes(q) || (item.meta && item.meta.toLowerCase().includes(q))
    );

    return [...staticFiltered, ...citizenMatches, ...tokenMatches];
  }, [query, citizens, workItems, theme, density, navigate, onClose, onOpenQuickEntry, toggleTheme, toggleDensity]);

  useEffect(() => {
    setActiveIdx(0);
  }, [items.length]);

  const handleKeyDown = (e: React.KeyboardEvent) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActiveIdx((prev) => (items.length > 0 ? (prev + 1) % items.length : 0));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActiveIdx((prev) => (items.length > 0 ? (prev - 1 + items.length) % items.length : 0));
    } else if (e.key === 'Enter') {
      e.preventDefault();
      if (items[activeIdx]) items[activeIdx].run();
    }
  };

  let currentGroup = '';

  return (
    <Modal isOpen={isOpen} onClose={onClose} title="Command Palette" subtitle="Jump to any page, citizen, token, or action" size="md">
      <div onKeyDown={handleKeyDown}>
        <div style={{ position: 'relative', marginBottom: '12px' }}>
          <Search
            size={16}
            style={{ position: 'absolute', left: '12px', top: '50%', transform: 'translateY(-50%)', color: 'var(--text-subtle)', pointerEvents: 'none' }}
          />
          <input
            type="text"
            className="form-control"
            placeholder="Type a route, citizen name, mobile, or TK-..."
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            aria-label="Search commands"
            style={{ paddingLeft: '38px' }}
            autoFocus
          />
        </div>

        <div className="command-palette-list" role="listbox" aria-label="Command results">
          {items.length === 0 ? (
            <div style={{ padding: '24px', textAlign: 'center', color: 'var(--text-muted)', fontSize: 'var(--text-small)' }}>
              No matching commands or records.
            </div>
          ) : (
            items.map((item, idx) => {
              const showHeader = item.group !== currentGroup;
              currentGroup = item.group;
              return (
                <React.Fragment key={item.id}>
                  {showHeader && <div className="command-group-label">{item.group}</div>}
                  <button
                    type="button"
                    role="option"
                    aria-selected={idx === activeIdx}
                    className="command-item"
                    onMouseEnter={() => setActiveIdx(idx)}
                    onClick={item.run}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', gap: '10px', minWidth: 0 }}>
                      <span style={{ color: idx === activeIdx ? 'var(--accent-text)' : 'var(--text-muted)', display: 'flex' }}>
                        {item.icon}
                      </span>
                      <div style={{ minWidth: 0 }}>
                        <div style={{ fontWeight: 500, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>
                          {item.label}
                        </div>
                        {item.meta && (
                          <div style={{ fontSize: 'var(--text-caption)', color: 'var(--text-muted)' }}>
                            {item.meta}
                          </div>
                        )}
                      </div>
                    </div>
                    {item.shortcut && <span className="nav-kbd-hint">{item.shortcut}</span>}
                  </button>
                </React.Fragment>
              );
            })
          )}
        </div>
      </div>
    </Modal>
  );
};
