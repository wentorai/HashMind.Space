import { useState, useEffect, useRef } from 'react';
import { Link, Outlet, useLocation, useNavigate } from '@umijs/max';

const NAV_LINKS = [
  { text: 'Leaderboard', href: '/leaderboard' },
  { text: 'Hive', href: '/hive' },
  { text: 'Wiki', href: '/wiki' },
  { text: 'Blog', href: '/blog' },
];

function Navbar() {
  const location = useLocation();
  const isSynapse = location.pathname === '/synapse';
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    setMenuOpen(false);
  }, [location.pathname]);

  useEffect(() => {
    if (!menuOpen) return;
    const handleClick = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    };
    document.addEventListener('click', handleClick);
    return () => document.removeEventListener('click', handleClick);
  }, [menuOpen]);

  return (
    <nav className="navbar" ref={menuRef} aria-label="Main navigation">
      <div className="nav-inner">
        <Link to="/" className="nav-logo">
          <svg className="nav-logo-icon" xmlns="http://www.w3.org/2000/svg" viewBox="215 215 370 370" width="32" height="32">
            <defs>
              <polygon id="hxD" points="0,-56.5 48.93,-28.25 48.93,28.25 0,56.5 -48.93,28.25 -48.93,-28.25" fill="#232323" stroke="#4E4E4E" strokeWidth="2" strokeLinejoin="round"/>
              <polygon id="hxG" points="0,-56.5 48.93,-28.25 48.93,28.25 0,56.5 -48.93,28.25 -48.93,-28.25" fill="#33F92A"/>
            </defs>
            <use href="#hxD" x="374.02" y="310"/>
            <use href="#hxD" x="322.06" y="400"/>
            <use href="#hxD" x="425.98" y="400"/>
            <use href="#hxD" x="270.10" y="490"/>
            <use href="#hxD" x="374.02" y="490"/>
            <use href="#hxG" x="529.90" y="400"/>
            <use href="#hxG" x="477.94" y="490"/>
            <g fill="#23E10F" stroke="#23E10F">
              <polyline points="374.02,430 477.94,490 529.90,400" fill="none" strokeWidth="14" strokeLinecap="round" strokeLinejoin="round"/>
              <circle cx="374.02" cy="430" r="20" stroke="none"/>
              <circle cx="477.94" cy="490" r="20" stroke="none"/>
              <circle cx="529.90" cy="400" r="20" stroke="none"/>
            </g>
          </svg>
          <span className="nav-logo-text">HashMind</span>
        </Link>
        <div className="nav-links">
          {NAV_LINKS.map((l) => (
            <Link
              key={l.href}
              to={l.href}
              className={`nav-link ${location.pathname === l.href ? 'nav-link-active' : ''}`}
            >
              {l.text}
            </Link>
          ))}
        </div>
        <div className="nav-right">
          <Link
            to="/synapse"
            className={`protocol-badge ${isSynapse ? 'protocol-badge-active' : ''}`}
          >
            <span className="pulse-dot" />
            SYNAPSE v1.0
          </Link>
          <a
            href="https://github.com"
            target="_blank"
            rel="noopener noreferrer"
            className="nav-github"
            title="GitHub"
          >
            <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor">
              <path d="M12 0c-6.626 0-12 5.373-12 12 0 5.302 3.438 9.8 8.207 11.387.599.111.793-.261.793-.577v-2.234c-3.338.726-4.033-1.416-4.033-1.416-.546-1.387-1.333-1.756-1.333-1.756-1.089-.745.083-.729.083-.729 1.205.084 1.839 1.237 1.839 1.237 1.07 1.834 2.807 1.304 3.492.997.107-.775.418-1.305.762-1.604-2.665-.305-5.467-1.334-5.467-5.931 0-1.311.469-2.381 1.236-3.221-.124-.303-.535-1.524.117-3.176 0 0 1.008-.322 3.301 1.23.957-.266 1.983-.399 3.003-.404 1.02.005 2.047.138 3.006.404 2.291-1.552 3.297-1.23 3.297-1.23.653 1.653.242 2.874.118 3.176.77.84 1.235 1.911 1.235 3.221 0 4.609-2.807 5.624-5.479 5.921.43.372.823 1.102.823 2.222v3.293c0 .319.192.694.801.576 4.765-1.589 8.199-6.086 8.199-11.386 0-6.627-5.373-12-12-12z" />
            </svg>
          </a>
          <button
            className="nav-hamburger"
            onClick={() => setMenuOpen((v) => !v)}
            aria-label="Toggle menu"
          >
            {menuOpen ? '✕' : '☰'}
          </button>
        </div>
      </div>
      {menuOpen && (
        <div className="nav-mobile-menu">
          {NAV_LINKS.map((l) => (
            <Link key={l.href} to={l.href}>
              {l.text}
            </Link>
          ))}
        </div>
      )}
    </nav>
  );
}

export default function Layout() {
  const location = useLocation();
  const navigate = useNavigate();
  const isHive = location.pathname === '/hive';

  // One-time redirect: old hash routes (#/wiki/...) → clean URLs
  useEffect(() => {
    if (window.location.hash.startsWith('#/')) {
      const clean = window.location.hash.slice(1);
      navigate(clean, { replace: true });
    }
  }, []);

  return (
    <>
      {!isHive && <div className="radial-glow" />}
      <Navbar />
      <Outlet />
      {!isHive && (
        <footer className="footer">
          <div className="container footer-inner">
            <p>HashMind Space &copy; 2026. Built for Hashmind Citizens.</p>
            <div className="footer-links">
              <Link to="/synapse">SYNAPSE Protocol</Link>
              <Link to="/wiki">Wiki</Link>
              <a href="https://github.com" target="_blank" rel="noopener noreferrer">
                GitHub ↗
              </a>
              <a href="mailto:support@hashmind.space">support@hashmind.space</a>
              <span className="footer-status">Status: All Systems Operational</span>
            </div>
          </div>
        </footer>
      )}
    </>
  );
}
