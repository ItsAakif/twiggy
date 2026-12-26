// Single-select chip group for the diet field. Presentational: the selected
// value and the change callback come from the parent, so the same component
// serves the profile editor and any later form.

import { Chip } from '../primitives';

export interface ChipOption {
  value: string;
  label: string;
}

export interface DietChipsProps {
  value: string;
  onChange: (value: string) => void;
  options: ChipOption[];
}

export function DietChips({ value, onChange, options }: DietChipsProps) {
  return (
    <div className="flex flex-wrap gap-2" role="group" aria-label="Diet">
      {options.map((option) => (
        <Chip
          key={option.value}
          selected={option.value === value}
          onClick={() => onChange(option.value)}
        >
          {option.label}
        </Chip>
      ))}
    </div>
  );
}
