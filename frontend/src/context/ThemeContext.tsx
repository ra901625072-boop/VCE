import React, { createContext, useContext, useEffect, useState } from 'react';
import { Sun, Moon } from 'lucide-react';

export type Theme = 'dark' | 'light';
export type Density = 'comfortable' | 'compact';

interface ThemeContextType {
  theme: Theme;
  toggleTheme: () => void;
  setTheme: (theme: Theme) => void;
  density: Density;
  setDensity: (density: Density) => void;
  toggleDensity: () => void;
}

const ThemeContext = createContext<ThemeContextType | undefined>(undefined);

export const ThemeProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [theme, setThemeState] = useState<Theme>(() => {
    const saved = localStorage.getItem('vce_theme') as Theme | null;
    if (saved === 'dark' || saved === 'light') return saved;
    return window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light';
  });

  const [density, setDensityState] = useState<Density>(() => {
    const saved = localStorage.getItem('vce_density') as Density | null;
    return saved === 'compact' ? 'compact' : 'comfortable';
  });

  useEffect(() => {
    document.documentElement.setAttribute('data-theme', theme);
    localStorage.setItem('vce_theme', theme);
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) {
      meta.setAttribute('content', theme === 'dark' ? '#0B0B0D' : '#F6F6F7');
    }
    try {
      (window as any).AndroidBridge?.setSystemTheme?.(theme === 'dark');
    } catch {
      // Ignore outside native WebView
    }
  }, [theme]);

  useEffect(() => {
    document.documentElement.setAttribute('data-density', density);
    localStorage.setItem('vce_density', density);
  }, [density]);

  const toggleTheme = () => setThemeState((prev) => (prev === 'dark' ? 'light' : 'dark'));
  const setTheme = (t: Theme) => setThemeState(t);
  const setDensity = (d: Density) => setDensityState(d);
  const toggleDensity = () => setDensityState((prev) => (prev === 'comfortable' ? 'compact' : 'comfortable'));

  return (
    <ThemeContext.Provider value={{ theme, toggleTheme, setTheme, density, setDensity, toggleDensity }}>
      {children}
    </ThemeContext.Provider>
  );
};

export const useTheme = () => {
  const context = useContext(ThemeContext);
  if (!context) {
    throw new Error('useTheme must be used within a ThemeProvider');
  }
  return context;
};

export const ThemeToggleButton: React.FC<{ id?: string; className?: string }> = ({
  id = 'btn-theme-switch-top',
  className = '',
}) => {
  const { theme, toggleTheme } = useTheme();
  const isDark = theme === 'dark';

  return (
    <button
      className={`btn-theme-toggle ${className}`}
      id={id}
      onClick={toggleTheme}
      title={isDark ? 'Switch to Light Mode' : 'Switch to Dark Mode'}
      aria-label={isDark ? 'Switch to Light Mode' : 'Switch to Dark Mode'}
      type="button"
    >
      <span className="theme-icon" aria-hidden="true">
        {isDark ? <Sun size={15} strokeWidth={2} /> : <Moon size={15} strokeWidth={2} />}
      </span>
      <span className="theme-text">{isDark ? 'Light' : 'Dark'}</span>
    </button>
  );
};
