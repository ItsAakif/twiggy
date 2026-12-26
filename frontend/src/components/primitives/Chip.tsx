// Chip primitive for the redesign: a toggle button rendered as a full radius
// pill. The selected state is exposed through aria-pressed and a brand tint
// fill, so state is never color only.

import type { ButtonHTMLAttributes } from 'react';
import { cn } from './utils';

export interface ChipProps
  extends ButtonHTMLAttributes<HTMLButtonElement> {
  selected?: boolean;
}

export function Chip({
  selected = false,
  className,
  type = 'button',
  ...rest
}: ChipProps) {
  return (
    <button
      type={type}
      aria-pressed={selected}
      className={cn(
        [
          'inline-flex min-h-11 items-center gap-2 rounded-[var(--radius-full)]',
          'border px-4 text-sm font-medium transition-colors',
          'focus-visible:outline-2 focus-visible:outline-[var(--brand-strong)]',
        ].join(' '),
        selected
          ? [
              'border-[var(--brand-strong)]',
              'bg-[var(--color-surface-brand-tint)]',
              'text-[var(--brand-strong)]',
            ]
          : [
              'border-[var(--color-border-control)]',
              'bg-[var(--surface)] text-[var(--text)]',
            ],
        className,
      )}
      {...rest}
    />
  );
}
