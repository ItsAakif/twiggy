// Select primitive for the redesign: a native select with an optional visible
// label linked through htmlFor and id. Same target and focus rules as Input.

import { useId, type ReactNode, type SelectHTMLAttributes } from 'react';
import { cn } from './utils';

export interface SelectProps
  extends SelectHTMLAttributes<HTMLSelectElement> {
  label?: string;
  children?: ReactNode;
}

export function Select({ label, id, className, children, ...rest }: SelectProps) {
  const generatedId = useId();
  const selectId = id ?? generatedId;
  const field = (
    <select
      id={selectId}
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
    >
      {children}
    </select>
  );
  if (!label) {
    return field;
  }
  return (
    <div className="flex flex-col gap-1">
      <label
        htmlFor={selectId}
        className="text-sm font-medium text-[var(--text)]"
      >
        {label}
      </label>
      {field}
    </div>
  );
}
