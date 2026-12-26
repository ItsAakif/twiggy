// Hand-rolled mobile filter sheet: a bottom sheet over a dimmed overlay, with
// Escape to close, an overlay click to close, and a close button. No focus
// trap, matching the legacy drawer and the cart sheet. The filters themselves
// are controlled by the parent, so the sheet only presents them.

import { useEffect, type ReactNode } from 'react';
import { Button } from '../primitives';

export function FilterSheet({
  open,
  onClose,
  children,
}: {
  open: boolean;
  onClose: () => void;
  children: ReactNode;
}) {
  useEffect(() => {
    if (!open) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  if (!open) {
    return null;
  }

  return (
    <div
      className="fixed inset-0 z-40 flex flex-col justify-end"
      role="dialog"
      aria-modal="true"
      aria-label="Filters"
    >
      <button
        type="button"
        aria-label="Close filters"
        className="absolute inset-0 bg-black/40"
        onClick={onClose}
      />
      <div
        className={[
          'relative flex max-h-[85vh] flex-col gap-4 overflow-y-auto p-4 pb-8',
          'rounded-t-[var(--radius-xl)] border-t border-[var(--color-border-control)]',
          'bg-[var(--surface)] shadow-[var(--shadow-2)]',
        ].join(' ')}
      >
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-lg font-semibold text-[var(--text)]">Filters</h2>
          <Button variant="ghost" size="sm" onClick={onClose}>
            Close
          </Button>
        </div>
        {children}
      </div>
    </div>
  );
}
