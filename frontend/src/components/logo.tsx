/** Mark: three rising bars on an ink tile, with a spark on the tallest. */
export function Logo({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden>
      <rect width="32" height="32" rx="8" fill="var(--fg)" />
      <rect x="7.5" y="17" width="4.2" height="8" rx="1.2" fill="var(--bg)" />
      <rect x="13.9" y="12.5" width="4.2" height="12.5" rx="1.2" fill="var(--bg)" />
      <rect x="20.3" y="8" width="4.2" height="17" rx="1.2" fill="var(--bg)" />
      <circle cx="22.4" cy="5.6" r="1.6" fill="var(--spark)" />
    </svg>
  );
}
