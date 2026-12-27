// Wordmark: "Twiggy" in the text-safe strong brand token, optionally followed
// by " Genie" in an orange-range gradient. Real text, not SVG paths, so it
// stays selectable and accessible. The gradient light end is capped at
// #D96A00 (3.5:1 on white, passes AA for large text) because raw #FC8019
// (2.55:1) fails text contrast and the foundation forbids it for text.

export interface WordmarkProps {
  withGenie?: boolean;
  className?: string;
}

export function Wordmark({ withGenie = false, className }: WordmarkProps) {
  return (
    <span
      className={className}
      style={{ fontFamily: 'var(--font-display)', fontWeight: 700 }}
    >
      <span style={{ color: 'var(--brand-strong)' }}>Twiggy</span>
      {withGenie ? (
        <span
          style={{
            backgroundImage:
              'linear-gradient(90deg, var(--brand-strong), #D96A00)',
            WebkitBackgroundClip: 'text',
            backgroundClip: 'text',
            color: 'transparent',
          }}
        >
          {' '}
          Genie
        </span>
      ) : null}
    </span>
  );
}
