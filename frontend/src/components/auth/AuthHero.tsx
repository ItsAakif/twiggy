// Hero panel of the split-screen auth layout (owner reference image 3): a dark
// ink panel with the brand mark, the promise headline in brand orange and the
// auth-hero illustration kept in a tint circle. The parent owns the media
// query and simply does not render this panel below the md breakpoint, so the
// component itself stays purely presentational. The wordmark here is plain
// tint text rather than the Wordmark component: the Wordmark inline color is
// brand-strong, which fails contrast on the dark ink panel.

import { Illustration } from '../Illustration';
import { LogoMark } from '../brand';
import { cn } from '../primitives/utils';

export interface AuthHeroProps {
  className?: string;
}

export function AuthHero({ className }: AuthHeroProps) {
  return (
    <div
      className={cn(
        'flex flex-col items-center justify-center gap-8 p-8 text-center',
        'bg-[var(--color-ink)] text-[var(--color-surface-brand-tint)]',
        className,
      )}
    >
      <div className="flex items-center justify-center gap-2">
        <LogoMark size={36} title="Twiggy" />
        <span className="font-display text-xl font-bold">Twiggy Genie</span>
      </div>
      <div className="flex flex-col items-center gap-4">
        <p className="text-xs font-bold uppercase tracking-[0.2em] text-[var(--brand)]">
          Food ordering by chat
        </p>
        <p className="font-display text-4xl font-bold leading-tight">
          Tell Genie.{' '}
          <span className="italic text-[var(--brand)]">Eat well.</span>
        </p>
        <p className="mx-auto max-w-sm text-sm opacity-80">
          Type a craving in English or Hinglish. Diet and budget rules apply on
          their own.
        </p>
      </div>
      <div className="flex justify-center">
        <div className="rounded-full bg-[var(--color-surface-brand-tint)] p-6">
          <Illustration
            name="auth-hero"
            title="Fresh food ordered by chat"
            className="w-64"
          />
        </div>
      </div>
    </div>
  );
}
