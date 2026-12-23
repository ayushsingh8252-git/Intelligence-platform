export function Logo({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden>
      <rect width="32" height="32" rx="9" fill="var(--fg)" />
      <circle cx="16" cy="16" r="7.5" fill="none" stroke="var(--bg)" strokeWidth="2.2" />
      <circle cx="16" cy="16" r="2.6" fill="var(--accent)" />
      <path d="M16 4.5v4M16 23.5v4M4.5 16h4M23.5 16h4" stroke="var(--bg)" strokeWidth="2.2" strokeLinecap="round" />
    </svg>
  );
}
