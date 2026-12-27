// Quick chips for the chat empty state: one-tap Hinglish and English phrases
// that send their exact text through the existing send path. The phrases are
// allowlisted suggestion requests, so deterministic seeding engages.

import { Button } from '../primitives';
import { QUICK_CHIPS } from './suggestions';

export interface QuickChipsProps {
  onPick: (text: string) => void;
  chips?: string[];
}

export function QuickChips({ onPick, chips = QUICK_CHIPS }: QuickChipsProps) {
  return (
    <div role="group" aria-label="Quick picks" className="flex flex-wrap gap-2">
      {chips.map((chip) => (
        <Button
          key={chip}
          variant="secondary"
          size="sm"
          className="rounded-[var(--radius-full)]"
          onClick={() => onPick(chip)}
        >
          {chip}
        </Button>
      ))}
    </div>
  );
}
