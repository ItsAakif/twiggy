// Line icons for the suggestion cards, on the landing page and in the chat
// empty state. Hand-drawn 24-grid stroke icons in currentColor so consumers
// set the color through text tokens; no icon dependency, no emoji. Each icon
// is decorative (aria-hidden) because the card text already names the action.

export type RequestIconName = 'sparkle' | 'tag' | 'bowl' | 'flame' | 'leafSlash';

export interface RequestIconProps {
  name: RequestIconName;
  className?: string;
}

const PATHS: Record<RequestIconName, string[]> = {
  // Four-point sparkle with a small companion star: the surprise pick.
  sparkle: [
    'M12 3l1.9 5.1L19 10l-5.1 1.9L12 17l-1.9-5.1L5 10l5.1-1.9z',
    'M18.5 15.5l.8 2.2 2.2.8-2.2.8-.8 2.2-.8-2.2-2.2-.8 2.2-.8z',
  ],
  // Price tag: the budget card.
  tag: [
    'M20.6 12.2L12.2 20.6a1.5 1.5 0 0 1-2.1 0L3.4 13.9V4.5a1 1 0 0 1 1-1h9.4'
    + 'l6.8 6.8a1.5 1.5 0 0 1 0 1.9z',
    'M7.5 7.5h.01',
  ],
  // Bowl with steam: the south Indian / biryani card.
  bowl: [
    'M4 12.5h16a8 8 0 0 1-16 0z',
    'M9 8.5c0-1.2 1.2-1.3 1.2-2.5',
    'M13.8 8.5c0-1.2 1.2-1.3 1.2-2.5',
  ],
  // Flame: the spicy card.
  flame: [
    'M12 3.5c2.2 2.8 5 4.8 5 8.5a5 5 0 0 1-10 0c0-1.8.8-3 1.8-4'
    + ' .1 1.6.9 2.6 1.9 2.9-.2-2.6-.7-4.9 1.3-7.4z',
  ],
  // Leaf with a slash: the allergen-avoidance card.
  leafSlash: [
    'M5 19C5 9.5 12.5 5 20 4c-1 7.5-5.5 15-15 15z',
    'M5 19c3-5 6.5-8.5 11-11',
    'M3.5 3.5l17 17',
  ],
};

export function RequestIcon({ name, className }: RequestIconProps) {
  return (
    <svg
      width="20"
      height="20"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={className}
    >
      {PATHS[name].map((d) => (
        <path key={d} d={d} />
      ))}
    </svg>
  );
}
