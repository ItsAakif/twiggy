// Hero panel of the split-screen auth layout: the brand illustration and a
// short promise beside the form on desktop. The parent owns the media query
// and simply does not render this panel below the md breakpoint, so the
// component itself stays purely presentational.

import { Illustration } from '../Illustration';
import { cn } from '../primitives/utils';

export interface AuthHeroProps {
  className?: string;
}

export function AuthHero({ className }: AuthHeroProps) {
  return (
    <div
      className={cn(
        'flex flex-col items-center justify-center gap-8 p-8 text-center',
        className,
      )}
    >
      <Illustration
        name="auth-hero"
        title="Fresh food ordered by chat"
        className="w-full max-w-sm"
      />
      <p className="max-w-md text-lg font-medium text-[var(--text)]">
        Diet, allergen and budget rules enforced in code on every order.
      </p>
    </div>
  );
}
