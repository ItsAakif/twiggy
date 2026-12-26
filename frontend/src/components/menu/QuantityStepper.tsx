// Quantity stepper for cart lines: minus and plus buttons around the current
// value. The minus button disables at min (default 1), the plus button at max
// when one is given, and every click reports the next value through onChange.
// The parent owns the value, so the stepper never stores state of its own.
// itemName disambiguates the button labels for screen readers when several
// steppers are on screen; without it the generic labels are used.

import { Button } from '../primitives';

export function QuantityStepper({
  value,
  onChange,
  min = 1,
  max,
  itemName,
}: {
  value: number;
  onChange: (next: number) => void;
  min?: number;
  max?: number;
  itemName?: string;
}) {
  const decreaseLabel = itemName
    ? `Decrease quantity for ${itemName}`
    : 'Decrease quantity';
  const increaseLabel = itemName
    ? `Increase quantity for ${itemName}`
    : 'Increase quantity';
  return (
    <div className="inline-flex items-center gap-1">
      <Button
        variant="secondary"
        size="sm"
        className="px-3"
        aria-label={decreaseLabel}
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
        aria-label={increaseLabel}
        disabled={max !== undefined && value >= max}
        onClick={() => onChange(value + 1)}
      >
        +
      </Button>
    </div>
  );
}
