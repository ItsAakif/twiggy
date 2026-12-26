// Suggestion chips for agent choice questions. Labels are untrusted model
// text: they render as React text children only, never as HTML, and a pick
// hands the exact label string to the existing send path, byte for byte what
// typing it would send. The pills use the primitives Button with a full radius
// override; Pressable is not used because it has no disabled prop and the
// disabled state must block picks natively.

import { Button } from '../primitives';

export interface SuggestionChipsProps {
  options: string[];
  onPick: (option: string) => void;
  disabled?: boolean;
}

export function SuggestionChips({
  options,
  onPick,
  disabled = false,
}: SuggestionChipsProps) {
  if (options.length === 0) {
    return null;
  }
  return (
    <div role="group" aria-label="Suggested replies" className="flex flex-wrap gap-2 pt-2">
      {options.map((option) => (
        <Button
          key={option}
          variant="secondary"
          size="sm"
          className="rounded-[var(--radius-full)]"
          disabled={disabled}
          onClick={() => onPick(option)}
        >
          {option}
        </Button>
      ))}
    </div>
  );
}
