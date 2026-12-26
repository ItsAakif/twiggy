// Card primitive for the redesign: a rounded surface with the card shadow.
// interactive adds a small hover lift for tappable cards.

import type { HTMLAttributes } from 'react';
import { cn } from './utils';

export interface CardProps extends HTMLAttributes<HTMLDivElement> {
  interactive?: boolean;
}

export function Card({ interactive = false, className, ...rest }: CardProps) {
  return (
    <div
      className={cn(
        [
          'rounded-[var(--radius-card)] border border-[var(--color-border)]',
          'bg-[var(--surface)] shadow-[var(--shadow-card)]',
        ].join(' '),
        interactive && 'transition-transform hover:-translate-y-1',
        className,
      )}
      {...rest}
    />
  );
}
