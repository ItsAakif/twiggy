// Cold-start wait overlay for the one-click practice accounts. The Render free
// instance sleeps after 15 minutes idle and needs up to a minute to wake, so a
// persona login can sit on a single request for most of a minute. Instead of a
// button that looks stuck, this overlay shows a live elapsed timer, a spinning
// ring and honest staged messages that name the cold start for what it is.
// The timer is elapsed time, never a fake percentage: the wait length is not
// knowable in advance, so the UI must not imply progress it cannot measure.

import { Button } from './primitives';

export interface BootWaitOverlayProps {
  /** Whole seconds since the request started. */
  elapsedSeconds: number;
  /** Persona name being signed in, shown in the heading. */
  personaName: string;
  onCancel: () => void;
}

function stageMessage(elapsedSeconds: number): string {
  if (elapsedSeconds < 10) {
    return 'Creating your practice account...';
  }
  if (elapsedSeconds < 30) {
    return 'Waking up the server. Free hosting sleeps when idle, so the first request '
      + 'can take up to a minute.';
  }
  return 'Still waking up. This cold start is expected on the free tier - hang tight, '
    + 'it responds on its own.';
}

export function BootWaitOverlay({ elapsedSeconds, personaName, onCancel }: BootWaitOverlayProps) {
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[var(--color-ink)]/40 p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Signing in"
    >
      <div
        className={[
          'flex w-full max-w-sm flex-col items-center gap-5 rounded-[var(--radius-card)]',
          'border border-[var(--color-border)] bg-[var(--surface)] p-8 text-center',
          'shadow-[var(--shadow-2)]',
        ].join(' ')}
      >
        <span
          aria-hidden="true"
          className={[
            'inline-block h-14 w-14 animate-spin rounded-full',
            'border-4 border-[var(--color-border)] border-t-[var(--brand)]',
            'motion-reduce:animate-none',
          ].join(' ')}
        />
        <div className="flex flex-col gap-1">
          <p className="font-display text-xl font-bold text-[var(--text)]">
            Signing you in as {personaName}
          </p>
          <p className="tnum text-3xl font-bold text-[var(--brand-strong)]">
            {elapsedSeconds}s
          </p>
        </div>
        <p role="status" className="text-sm leading-relaxed text-[var(--text-muted)]">
          {stageMessage(elapsedSeconds)}
        </p>
        <Button variant="secondary" size="sm" onClick={onCancel}>
          Cancel
        </Button>
      </div>
    </div>
  );
}
