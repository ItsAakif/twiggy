// Public landing page at '/': the minimal marketing home the owner approved
// (reference image 1) rebuilt on the Twiggy theme: ink hero card, brand
// orange accents, the brand mascot in a tint circle, our own suggestion copy
// and the brand wordmark. Every call to action routes through the hand-rolled
// router: anonymous visitors go to /auth, authenticated ones to /app. Copy is
// honest about what exists today: typing in English and Hinglish, diet and
// allergen filters, and per-order approval; no voice claim until speech lands.

import { LogoMark, Mascot, Wordmark } from '../components/brand';
import { Button } from '../components/primitives';
import { useAuth } from '../state/auth';
import { navigate } from '../utils/router';

// Our own suggestion copy (mirrors the chat hero cards). Clicking a card only
// navigates; nothing is sent to the backend from the landing page.
const REQUESTS = [
  'Surprise me',
  'A full meal under ₹300',
  'Dosa, idli and vada',
  'Chaat, pakora and rolls',
  'Something spicy without peanuts',
];

export function LandingView() {
  const { status } = useAuth();
  const authed = status === 'authenticated';
  const start = () => navigate(authed ? '/app' : '/auth');

  return (
    <div className="mx-auto flex min-h-screen w-full max-w-6xl flex-col gap-8 px-4 py-6">
      <header className="flex items-center justify-between gap-4">
        <div className="flex items-center gap-2">
          <LogoMark size={36} title="Twiggy" />
          <Wordmark withGenie className="text-xl" />
        </div>
        {authed ? (
          <Button variant="primary" size="sm" onClick={() => navigate('/app')}>
            Open app
          </Button>
        ) : (
          <Button variant="secondary" size="sm" onClick={() => navigate('/auth')}>
            Sign in
          </Button>
        )}
      </header>

      <section
        className={[
          'grid gap-8 rounded-[var(--radius-card)] p-8 md:grid-cols-2',
          'bg-[var(--color-ink)] text-[var(--color-surface-brand-tint)]',
          'md:items-center md:p-12',
        ].join(' ')}
      >
        <div className="flex flex-col items-start gap-5">
          <p className="text-xs font-bold uppercase tracking-[0.2em] text-[var(--brand)]">
            Conversational ordering
          </p>
          <h1 className="font-display text-4xl font-bold leading-tight md:text-5xl">
            Your next meal,{' '}
            <span className="italic text-[var(--brand)]">in your words.</span>
          </h1>
          <p className="max-w-md text-sm opacity-80 md:text-base">
            Type in English or Hinglish. Genie finds dishes that fit your diet
            and budget. You review every order.
          </p>
          <div className="flex flex-wrap items-center gap-4">
            <Button variant="primary" size="lg" onClick={start}>
              Start Ordering
            </Button>
            {authed ? null : (
              <button
                type="button"
                className="min-h-11 text-sm font-medium underline"
                onClick={() => navigate('/auth')}
              >
                New here? Create an account
              </button>
            )}
          </div>
        </div>
        <div className="flex justify-center">
          <div
            className={[
              'flex h-64 w-64 items-center justify-center rounded-full',
              'bg-[var(--color-surface-brand-tint)] md:h-80 md:w-80',
            ].join(' ')}
          >
            <Mascot expression="happy" size={220} title="Twiggy the Genie" />
          </div>
        </div>
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="font-display text-2xl font-bold text-[var(--text)]">
          Try a request
        </h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {REQUESTS.map((text) => (
            <button
              key={text}
              type="button"
              onClick={start}
              className={[
                'flex min-h-11 flex-col items-start justify-between gap-3',
                'rounded-[var(--radius-card)] border border-[var(--color-border)]',
                'bg-[var(--surface)] p-4 text-left text-sm text-[var(--text)]',
                'transition-colors hover:border-[var(--brand)]',
              ].join(' ')}
            >
              <span>{text}</span>
              <span aria-hidden="true" className="self-end text-[var(--brand-strong)]">
                →
              </span>
            </button>
          ))}
        </div>
      </section>

      <footer
        className={[
          'mt-auto flex flex-wrap items-center justify-between gap-3',
          'border-t border-[var(--color-border)] pt-4',
          'text-xs text-[var(--text-muted)]',
        ].join(' ')}
      >
        <div className="flex flex-wrap gap-4">
          <span>English and Hinglish</span>
          <span>Diet and allergy filters</span>
          <span>You approve every order</span>
        </div>
        <span>Simulation only · No payments or deliveries</span>
      </footer>
    </div>
  );
}
