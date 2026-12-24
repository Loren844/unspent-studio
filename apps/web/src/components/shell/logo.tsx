/** A vertical frame circled in wax pencil: the mark an editor puts on a good take. */
export function Logo({ className }: { className?: string }) {
  return (
    <svg viewBox="0 0 32 32" aria-hidden className={className}>
      <rect x="11" y="7" width="10" height="17.8" rx="1" className="fill-foreground" />
      <path
        d="M20.5 3.6C12 2 4.2 7.5 4 15.6 3.8 24 10.5 29.4 17.2 28.8 24.5 28.2 29 22 28 14.5 27.2 8.5 22 4.2 14.5 4.8"
        fill="none"
        strokeWidth="2.6"
        strokeLinecap="round"
        className="stroke-primary"
      />
    </svg>
  );
}
