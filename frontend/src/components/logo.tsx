/** Mark: three rising bars on an ink tile, with a spark on the tallest. `animated` grows the bars in once. */
export function Logo({ className, animated }: { className?: string; animated?: boolean }) {
  const bar = (delay: number): React.CSSProperties | undefined =>
    animated
      ? {
          transformBox: "fill-box",
          transformOrigin: "bottom",
          animation: `logo-bar 700ms cubic-bezier(0.22, 1, 0.36, 1) ${delay}ms both`,
        }
      : undefined;
  return (
    <svg viewBox="0 0 32 32" className={className} aria-hidden>
      <rect width="32" height="32" rx="8" fill="var(--fg)" />
      <rect x="7.5" y="17" width="4.2" height="8" rx="1.2" fill="var(--bg)" style={bar(80)} />
      <rect x="13.9" y="12.5" width="4.2" height="12.5" rx="1.2" fill="var(--bg)" style={bar(160)} />
      <rect x="20.3" y="8" width="4.2" height="17" rx="1.2" fill="var(--bg)" style={bar(240)} />
      <circle
        cx="22.4"
        cy="5.6"
        r="1.6"
        fill="var(--spark)"
        style={animated ? { transformBox: "fill-box", transformOrigin: "center", animation: "logo-spark 500ms cubic-bezier(0.22, 1, 0.36, 1) 620ms both" } : undefined}
      />
    </svg>
  );
}
