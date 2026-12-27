// Greeting hero for the chat empty state: the mascot, a time-of-day headline
// animated with the copied React Bits BlurText (static under
// prefers-reduced-motion), sub-copy that keeps the pinned "Ask Genie" string,
// the suggestion cards and the quick chips. Every card and chip sends its
// exact text through onSuggestion, which the view wires to the existing send
// path. Presentational only: the hour is injectable for tests and defaults to
// the current IST hour.

import { Mascot } from '../brand';
import { BlurText } from '../bits/BlurText';
import { currentIstHour, greetingForHour } from '../../utils/greeting';
import { QuickChips } from './QuickChips';
import { SuggestionCards } from './SuggestionCards';
import type { Suggestion } from './suggestions';

export interface GreetingHeroProps {
  profileName?: string | null;
  onSuggestion: (text: string) => void;
  suggestions: Suggestion[];
  hour?: number;
}

export function GreetingHero({
  profileName,
  onSuggestion,
  suggestions,
  hour,
}: GreetingHeroProps) {
  const greeting = greetingForHour(hour ?? currentIstHour(), profileName);
  return (
    <section
      aria-label="Greeting"
      className="flex flex-col items-center gap-4 py-6"
    >
      <Mascot expression="happy" size={96} />
      <div className="flex flex-col items-center gap-2 text-center">
        <BlurText
          text={greeting.headline}
          className="greeting-headline justify-center text-2xl font-bold text-[var(--text)]"
        />
        <p className="max-w-[420px] text-sm text-[var(--text-muted)]">
          Ask Genie for anything. Your diet and allergens are respected, and
          nothing is ordered without your yes.
        </p>
      </div>
      <div className="w-full">
        <SuggestionCards suggestions={suggestions} onPick={onSuggestion} />
      </div>
      <QuickChips onPick={onSuggestion} />
    </section>
  );
}
