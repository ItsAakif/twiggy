// Primitives shared by every view: buttons, labeled fields, filter chips, price
// text and state messages. All interactive elements are real buttons or inputs
// with visible labels, 44px minimum targets and the global ink focus ring.

import {
  useId,
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
  type ReactNode,
  type SelectHTMLAttributes,
} from 'react';
import { formatInr } from '../utils/money';

type ButtonVariant = 'primary' | 'secondary' | 'danger';

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
}

export function Button({ variant = 'primary', className = '', ...rest }: ButtonProps) {
  return (
    <button
      type="button"
      className={`btn btn-${variant} ${className}`.trim()}
      {...rest}
    />
  );
}

interface TextFieldProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string;
  hint?: string;
}

export function TextField({ label, hint, id, ...rest }: TextFieldProps) {
  const generatedId = useId();
  const inputId = id ?? generatedId;
  return (
    <div className="field">
      <label className="field-label" htmlFor={inputId}>
        {label}
      </label>
      <input id={inputId} className="input" {...rest} />
      {hint ? <p className="hint">{hint}</p> : null}
    </div>
  );
}

interface SelectFieldProps extends SelectHTMLAttributes<HTMLSelectElement> {
  label: string;
  children: ReactNode;
}

export function SelectField({ label, children, id, ...rest }: SelectFieldProps) {
  const generatedId = useId();
  const selectId = id ?? generatedId;
  return (
    <div className="field">
      <label className="field-label" htmlFor={selectId}>
        {label}
      </label>
      <select id={selectId} className="select" {...rest}>
        {children}
      </select>
    </div>
  );
}

interface CheckboxFieldProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string;
}

export function CheckboxField({ label, ...rest }: CheckboxFieldProps) {
  return (
    <label className="checkbox">
      <input type="checkbox" {...rest} />
      <span>{label}</span>
    </label>
  );
}

interface ChipProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  selected?: boolean;
}

export function Chip({ selected = false, className = '', children, ...rest }: ChipProps) {
  return (
    <button
      type="button"
      className={`chip ${selected ? 'chip-selected' : ''} ${className}`.trim()}
      aria-pressed={selected}
      {...rest}
    >
      {children}
      {selected ? (
        <>
          <svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true">
            <path
              d="M2 2 L10 10 M10 2 L2 10"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
            />
          </svg>
          <span className="visually-hidden">Remove filter</span>
        </>
      ) : null}
    </button>
  );
}

export function Price({
  amountInr,
  className = '',
}: {
  amountInr: number;
  className?: string;
}) {
  return <span className={`price tnum ${className}`.trim()}>{formatInr(amountInr)}</span>;
}

export function ErrorText({ message }: { message: string }) {
  return (
    <p className="error-text" role="alert">
      {message}
    </p>
  );
}

export function StateText({ children }: { children: ReactNode }) {
  return <p className="state-text">{children}</p>;
}
