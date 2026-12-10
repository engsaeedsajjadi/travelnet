export function Logo({ className }: { className?: string }) {
  return (
    <span className={className} aria-label="TravelNet">
      <svg viewBox="0 0 32 32" className="inline size-7 align-middle" aria-hidden>
        <defs>
          <linearGradient id="tn-g" x1="0" y1="0" x2="1" y2="1">
            <stop offset="0" stopColor="var(--color-glacier-400)" />
            <stop offset="1" stopColor="var(--color-glacier-600)" />
          </linearGradient>
        </defs>
        <rect width="32" height="32" rx="9" fill="var(--color-midnight-900)" />
        <path
          d="M7 19.5c5-1 9.5-4.6 13-10.5l1.6 1.2c-2.2 4.4-1.8 8.6.9 12.3-4.7-2.5-10-3.3-15.5-3z"
          fill="url(#tn-g)"
        />
        <circle cx="10" cy="11" r="1.6" fill="var(--color-titanium-200)" />
      </svg>
      <span className="ms-2 align-middle text-lg font-extrabold tracking-tight">
        تراول<span className="text-accent">نت</span>
      </span>
    </span>
  );
}
