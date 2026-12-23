import Link from "next/link";

export default function NotFound() {
  return (
    <div className="grid min-h-dvh place-items-center p-6">
      <div className="text-center">
        <div className="font-mono text-[12px] text-subtle">404</div>
        <h1 className="mt-2 font-display text-[22px]">Page not found</h1>
        <p className="mt-1 text-sm text-muted">The page you’re looking for doesn’t exist or was moved.</p>
        <Link href="/dashboard" className="mt-5 inline-flex h-9 items-center rounded-lg bg-fg px-4 text-[13px] font-medium text-bg">
          Go to dashboard
        </Link>
      </div>
    </div>
  );
}
