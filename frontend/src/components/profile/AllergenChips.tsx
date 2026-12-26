// Multi-select chip group for the allergen field. Clicking a chip toggles it
// and reports the next array through onChange, so the parent only stores the
// result. Presentational apart from that toggle computation.

import { Chip } from '../primitives';
import type { ChipOption } from './DietChips';

export interface AllergenChipsProps {
  value: string[];
  onChange: (value: string[]) => void;
  options: ChipOption[];
}

export function AllergenChips({ value, onChange, options }: AllergenChipsProps) {
  function toggle(optionValue: string): void {
    onChange(
      value.includes(optionValue)
        ? value.filter((item) => item !== optionValue)
        : [...value, optionValue],
    );
  }
  return (
    <div
      className="flex flex-wrap gap-2"
      role="group"
      aria-label="Allergens to avoid"
    >
      {options.map((option) => (
        <Chip
          key={option.value}
          selected={value.includes(option.value)}
          onClick={() => toggle(option.value)}
        >
          {option.label}
        </Chip>
      ))}
    </div>
  );
}
