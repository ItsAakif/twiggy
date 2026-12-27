// Public landing page at '/': the minimal marketing home the owner approved
// (reference image 1 for structure only) rebuilt on the Twiggy theme with its
// own words so the page does not resemble the reference: ink hero card, a
// hand-drawn plate scene in brand colors, line icons on the request cards and
// an honest footer. Every call to action routes through the hand-rolled
// router: anonymous visitors go to /auth, authenticated ones to /app. Copy
// claims only what exists today: typing in English and Hinglish, diet and
// allergen filters, and nothing ordered without an explicit yes.

import { Illustration } from '../components/Illustration';
import { LogoMark, Wordmark } from '../components/brand';
import Silk from '../components/bits/Silk';
import { RequestIcon, type RequestIconName } from '../components/chat/requestIcons';
import { Button } from '../components/primitives';
import { useAuth } from '../state/auth';
import { navigate } from '../utils/router';

// Our own suggestion copy (mirrors the chat hero cards). Clicking a card only
// navigates; nothing is sent to the backend from the landing page.
const REQUESTS: { text: string; icon: RequestIconName }[] = [
  { text: 'Surprise me', icon: 'gift' },
  { text: 'A full meal under ₹300', icon: 'wallet' },
  { text: 'Dosa, idli and vada', icon: 'bowl' },
  { text: 'Chaat, pakora and rolls', icon: 'flame' },
  { text: 'Something spicy without peanuts', icon: 'leafOff' },
];

export function LandingView() {
  const { status } = useAuth();
  const authed = status === 'authenticated';
  const start = () => navigate(authed ? '/app' : '/auth');

  return (
    <div className="relative mx-auto flex min-h-screen w-full max-w-6xl flex-col gap-8 px-4 py-6">
      {/* Brand-tinted silk wash behind the whole page. The body gradient shows
          through the canvas alpha; without WebGL the layer renders nothing and
          the gradient alone remains. Decorative and inert. */}
      <div
        className="pointer-events-none fixed inset-0 -z-10 opacity-80"
        aria-hidden="true"
      >
        <Silk
          lightMode
          color="#F3D3AC"
          sheenColor="#FFFFFF"
          speed={2.5}
          scale={1}
          noiseIntensity={0.5}
          sheen={0.4}
          depth={0.35}
          glow={0.15}
          ripple={0.8}
          wave={0.8}
          fade={0.35}
          mouseInteraction
          interactionStrength={0.6}
          clickRipple
        />
      </div>
      <header
        className={[
          'flex items-center justify-between gap-4 pb-4',
          'border-b border-[var(--color-border)]',
        ].join(' ')}
      >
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
          'shadow-[var(--shadow-2)] md:items-center md:p-12',
        ].join(' ')}
      >
        <div className="flex flex-col items-start gap-5">
          <p className="text-xs font-bold uppercase tracking-[0.2em] text-[var(--brand)]">
            Chat-first food ordering
          </p>
          <h1 className="text-balance font-display text-4xl font-bold leading-tight md:text-5xl">
            Ask for dinner.{' '}
            <span className="italic text-[var(--brand)]">Get dinner.</span>
          </h1>
          <p className="max-w-md text-sm opacity-80 md:text-base">
            Type a craving, a budget or an ingredient to avoid. Genie searches
            the full menu and never orders without your yes.
          </p>
          <div className="flex flex-wrap items-center gap-4">
            <Button variant="primary" size="lg" onClick={start}>
              Chat with Genie
            </Button>
            {authed ? null : (
              <button
                type="button"
                className="min-h-11 text-sm font-medium underline"
                onClick={() => navigate('/auth')}
              >
                First time here? Make an account
              </button>
            )}
          </div>
        </div>
        <div className="flex justify-center">
          <Illustration
            name="plate"
            title="A plate with naan, curry, rice and tomatoes"
            className="w-64 md:w-80"
          />
        </div>
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="font-display text-2xl font-bold text-[var(--text)]">
          Things you can ask
        </h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {REQUESTS.map((request) => (
            <button
              key={request.text}
              type="button"
              onClick={start}
              className={[
                'flex min-h-11 flex-col items-start justify-between gap-3',
                'rounded-[var(--radius-card)] border border-[var(--color-border)]',
                'bg-[var(--surface)] p-4 text-left text-sm text-[var(--text)]',
                'shadow-[var(--shadow-1)] transition-colors hover:border-[var(--brand)]',
              ].join(' ')}
            >
              <span className="flex w-full items-center justify-between">
                <RequestIcon name={request.icon} />
                <span aria-hidden="true" className="text-[var(--brand-strong)]">
                  →
                </span>
              </span>
              <span>{request.text}</span>
            </button>
          ))}
        </div>
      </section>

      <footer
        className={[
          'mt-auto flex flex-wrap items-center justify-between gap-3',
          'border-t border-[var(--color-border)] pt-4',
          'text-xs text-[var(--text)]',
        ].join(' ')}
      >
        <div className="flex flex-wrap gap-4">
          <span>English and Hinglish</span>
          <span>Diet and allergy filters</span>
          <span>Nothing ordered without your yes</span>
        </div>
        <span>Practice mode · No real orders or payments</span>
      </footer>
    </div>
  );
}
