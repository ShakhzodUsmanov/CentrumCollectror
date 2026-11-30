import { useState } from 'react';

// Theme is applied as data-theme on <html>; an inline script in index.html sets
// it before first paint (localStorage 'theme', falling back to the OS scheme).
function currentTheme() {
  return document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light';
}

export default function Header() {
  const [theme, setTheme] = useState(currentTheme);

  function toggleTheme() {
    const next = theme === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = next;
    localStorage.setItem('theme', next);
    setTheme(next);
  }

  return (
    <header className="app-header">
      <div className="app-title">
        <span className="app-icon">✈</span>
        <h1>CentrumAir — Price Tracker</h1>
      </div>
      <div className="header-actions">
        <button
          className="btn btn-ghost"
          onClick={toggleTheme}
          title={theme === 'dark' ? 'Switch to light theme' : 'Switch to dark theme'}
        >
          {theme === 'dark' ? '☀️ Light' : '🌙 Dark'}
        </button>
        <a href="/admin" className="btn btn-ghost">⚙ Admin</a>
      </div>
    </header>
  );
}
