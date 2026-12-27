// Button primitive for the redesign. Variants map to tokens.css variables:
// primary is the brand orange fill (the same #FC8019 as the logo) with ink
// text (5.41:1, AA), secondary is a surface fill with a control border, ghost
// is transparent brand-strong text. Every size keeps the 44px minimum target
// and a visible focus outline.

import { cva, type VariantProps } from 'class-variance-authority';
import type { ButtonHTMLAttributes } from 'react';
import { cn } from './utils';

const buttonStyles = cva(
  [
    'inline-flex items-center justify-center gap-2 rounded-[var(--radius-md)]',
    'font-medium transition-colors',
    'focus-visible:outline-2 focus-visible:outline-[var(--brand-strong)]',
    'disabled:cursor-not-allowed disabled:opacity-50',
  ].join(' '),
  {
    variants: {
      variant: {
        primary: 'bg-[var(--color-action)] text-[var(--color-on-action)]',
        secondary: [
          'border border-[var(--color-border-control)]',
          'bg-[var(--surface)] text-[var(--text)]',
        ],
        ghost: 'bg-transparent text-[var(--brand-strong)]',
      },
      size: {
        sm: 'min-h-11 px-3 text-sm',
        md: 'min-h-11 px-4 text-base',
        lg: 'min-h-12 px-6 text-lg',
      },
    },
    defaultVariants: { variant: 'primary', size: 'md' },
  },
);

export interface ButtonProps
  extends ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonStyles> {}

export function Button({
  className,
  variant,
  size,
  type = 'button',
  ...rest
}: ButtonProps) {
  return (
    <button
      type={type}
      className={cn(buttonStyles({ variant, size }), className)}
      {...rest}
    />
  );
}
