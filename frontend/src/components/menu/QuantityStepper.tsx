// Quantity stepper for cart lines: minus and plus buttons around the current
// value. The minus button disables at min (default 1), the plus button at max
// when one is given, and every click reports the next value through onChange.
// The parent owns the value, so the stepper never stores state of its own.

import { Button } from '../primitives';

export function QuantityStepper({
  value,
  onChange,
  min = 1,
  max,
}: {
  value: number;
  onChange: (next: number) => void;
  min?: number;
  max?: number;
}) {
  return (
    <div className="inline-flex items-center gap-1">
      <Button
        variant="secondary"
        size="sm"
        className="px-3"
        aria-label="Decrease quantity"
        disabled={value <= min}
        onClick={() => onChange(value - 1)}
      >
        -
      </Button>
      <span
        className="min-w-8 text-center text-sm font-semibold tabular-nums text-[var(--text)]"
        aria-label={`Quantity ${value}`}
      >
        {value}
      </span>
      <Button
        variant="secondary"
        size="sm"
        className="px-3"
        aria-label="Increase quantity"
        disabled={max !== undefined && value >= max}
        onClick={() => onChange(value + 1)}
      >
        +
      </Button>
    </div>
  );
}
