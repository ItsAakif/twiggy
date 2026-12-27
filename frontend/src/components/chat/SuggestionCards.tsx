// Suggestion cards for the chat empty state. Each card is one button that
// hands its exact message to onPick, so a click sends byte-identical text to
// typing it. The card shell is the copied React Bits SpotlightCard (see
// components/bits/LICENSE-note.md), which stays static under
// prefers-reduced-motion. Text uses the text tokens only, never the identity
// orange.

import { SpotlightCard } from '../bits/SpotlightCard';
import { RequestIcon, type RequestIconName } from './requestIcons';
import type { Suggestion } from './suggestions';

// One line icon per suggestion id, decorative beside the card text.
const ICONS: Record<string, RequestIconName> = {
  surprise: 'sparkle',
  budget: 'tag',
  south: 'bowl',
  biryani: 'bowl',
  spicy: 'flame',
};

export interface SuggestionCardsProps {
  suggestions: Suggestion[];
  onPick: (text: string) => void;
}

export function SuggestionCards({ suggestions, onPick }: SuggestionCardsProps) {
  return (
    <div
      role="group"
      aria-label="Suggestions"
      className="grid grid-cols-1 gap-3 sm:grid-cols-2"
    >
      {suggestions.map((suggestion) => (
        <SpotlightCard key={suggestion.id}>
          <button
            type="button"
            onClick={() => onPick(suggestion.message)}
            className={[
              'flex min-h-11 w-full flex-col gap-1 p-4 text-left',
              'focus-visible:outline-2 focus-visible:outline-[var(--brand-strong)]',
            ].join(' ')}
          >
            <span className="flex items-center gap-2 text-sm font-semibold text-[var(--text)]">
              <RequestIcon
                name={ICONS[suggestion.id] ?? 'sparkle'}
                className="text-[var(--brand-strong)]"
              />
              {suggestion.title}
            </span>
            <span className="text-xs text-[var(--text-muted)]">
              {suggestion.subtitle}
            </span>
          </button>
        </SpotlightCard>
      ))}
    </div>
  );
}
