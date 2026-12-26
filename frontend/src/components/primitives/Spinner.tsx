// Spinner primitive for the redesign: a status role ring with a screen reader
// label. The spin animation is disabled under prefers-reduced-motion. The
// class list is a plain string on purpose: the ring uses a border color
// shorthand plus a top border color, and keeping it out of tailwind-merge
// guarantees neither declaration is dropped.

export interface SpinnerProps {
  label?: string;
}

export function Spinner({ label = 'Loading' }: SpinnerProps) {
  return (
    <span role="status" className="inline-flex items-center gap-2">
      <span
        aria-hidden="true"
        className={[
          'inline-block h-5 w-5 animate-spin rounded-full',
          'border-2 border-[var(--color-border)]',
          'border-t-[var(--brand-strong)] motion-reduce:animate-none',
        ].join(' ')}
      />
      <span className="sr-only">{label}</span>
    </span>
  );
}
