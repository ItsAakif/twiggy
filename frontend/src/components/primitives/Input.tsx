// Input primitive for the redesign: a native input with an optional visible
// label linked through htmlFor and id. 44px minimum target, control border,
// visible focus outline.

import { useId, type InputHTMLAttributes } from 'react';
import { cn } from './utils';

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label?: string;
}

export function Input({ label, id, className, ...rest }: InputProps) {
  const generatedId = useId();
  const inputId = id ?? generatedId;
  const field = (
    <input
      id={inputId}
      className={cn(
        [
          'min-h-11 w-full rounded-[var(--radius-md)] px-3',
          'border border-[var(--color-border-control)]',
          'bg-[var(--surface)] text-[var(--text)]',
          'focus-visible:outline-2 focus-visible:outline-[var(--brand-strong)]',
        ].join(' '),
        className,
      )}
      {...rest}
    />
  );
  if (!label) {
    return field;
  }
  return (
    <div className="flex flex-col gap-1">
      <label
        htmlFor={inputId}
        className="text-sm font-medium text-[var(--text)]"
      >
        {label}
      </label>
      {field}
    </div>
  );
}
