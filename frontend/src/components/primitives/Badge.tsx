// Badge primitive for the redesign: a small radius label whose tone maps to
// the semantic text tokens (veg, nonveg, info, warn, success). Text is never
// the only carrier: consumers pair the badge with a word.

import { cva, type VariantProps } from 'class-variance-authority';
import type { HTMLAttributes } from 'react';
import { cn } from './utils';

const badgeStyles = cva(
  [
    'inline-flex items-center rounded-[var(--radius-sm)] px-2 py-1',
    'bg-[var(--surface-muted)] text-xs font-medium',
  ].join(' '),
  {
    variants: {
      tone: {
        veg: 'text-[var(--color-accent)]',
        nonveg: 'text-[var(--color-nonveg)]',
        info: 'text-[var(--brand-strong)]',
        warn: 'text-[var(--color-allergen)]',
        success: 'text-[var(--color-rating)]',
      },
    },
    defaultVariants: { tone: 'info' },
  },
);

export interface BadgeProps
  extends HTMLAttributes<HTMLSpanElement>,
    VariantProps<typeof badgeStyles> {}

export function Badge({ tone, className, ...rest }: BadgeProps) {
  return <span className={cn(badgeStyles({ tone }), className)} {...rest} />;
}
