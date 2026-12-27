// Public landing page at '/': the minimal marketing home the owner approved
// (reference image 1 for structure only) rebuilt on the Twiggy theme with its
// own words so the page does not resemble the reference: a glass hero card, a
// hand-drawn plate scene in brand colors, glass request cards and an honest
// footer over a sky image backdrop. Cards and panes use the Glisse Glass
// component (MIT, npm dependency) for the Apple Liquid Glass material. Every
// call to action routes through the hand-rolled router: anonymous visitors go
// to /auth, authenticated ones to /app. Copy claims only what exists today:
// typing in English and Hinglish, diet and allergen filters, voice input in
// supporting browsers, and nothing ordered without an explicit yes.

import { Glass } from 'glisse';
import { useEffect, useRef, useState } from 'react';
import { Illustration } from '../components/Illustration';
import { BootWaitOverlay } from '../components/BootWaitOverlay';
import { LogoMark, Wordmark } from '../components/brand';
import { RequestIcon, type RequestIconName } from '../components/chat/requestIcons';
import { Button } from '../components/primitives';
import { useAuth } from '../state/auth';
import { setPendingAsk } from '../utils/pendingAsk';
import { currentPath, navigate } from '../utils/router';
import { PERSONAS, type Persona } from './personas';
// Owner-provided sunset sky photo (webp, 860x483), used as the page
// backdrop under the frosted glass panes.
import sky from '../assets/sky.webp?url';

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
  const { status, loginDemo } = useAuth();
  const authed = status === 'authenticated';
  const [pendingPersona, setPendingPersona] = useState<string | null>(null);
  const [demoError, setDemoError] = useState<string | null>(null);
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  const abortRef = useRef<AbortController | null>(null);
  const startedAtRef = useRef(0);
  const start = (ask?: string) => {
    if (ask) {
      // Carry the card's exact words into the chat composer, even across the
      // /auth detour for anonymous visitors.
      setPendingAsk(ask);
    }
    navigate(authed ? '/app' : '/auth');
  };

  // Live elapsed timer while a persona login is in flight: the free backend
  // can take up to a minute to wake, and the overlay shows that wait honestly.
  useEffect(() => {
    if (pendingPersona === null) {
      return;
    }
    const id = window.setInterval(() => {
      setElapsedSeconds(Math.floor((Date.now() - startedAtRef.current) / 1000));
    }, 500);
    return () => window.clearInterval(id);
  }, [pendingPersona]);

  // One click mints a fresh practice account with the persona's profile and
  // enters the app as that user; nothing is charged and the cart stays theirs.
  const tryPersona = async (persona: Persona) => {
    setDemoError(null);
    setPendingPersona(persona.id);
    setElapsedSeconds(0);
    startedAtRef.current = Date.now();
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      await loginDemo(persona.profile, persona.name, controller.signal);
      navigate('/app');
    } catch (cause) {
      if (cause instanceof DOMException && cause.name === 'AbortError') {
        // Cancelled from the overlay: back to the landing page, no error.
        return;
      }
      const waited = Math.floor((Date.now() - startedAtRef.current) / 1000);
      setDemoError(
        waited >= 15
          ? 'Could not create the practice account. The server may still be waking up - '
            + 'wait a minute and try again.'
          : 'Could not create the practice account. Check your connection and try again.',
      );
    } finally {
      setPendingPersona(null);
      abortRef.current = null;
    }
  };

  const cancelPersona = () => {
    abortRef.current?.abort();
  };

  const pendingName =
    PERSONAS.find((persona) => persona.id === pendingPersona)?.name ?? '';

  return (
    <div className="relative mx-auto flex min-h-screen w-full max-w-6xl flex-col gap-8 px-4 py-6">
      {/* Sunset sky photo backdrop, fixed behind the whole page. Same origin,
          so the frosted glass can bend it in every browser without CORS. */}
      <img
        src={sky}
        alt=""
        aria-hidden="true"
        className={[
          'pointer-events-none fixed inset-0 -z-10 h-full w-full',
          'object-cover opacity-85 brightness-90',
        ].join(' ')}
      />
      {/* Fine grain over the photo so the backdrop reads textured */}
      <div
        aria-hidden="true"
        className="bg-grain pointer-events-none fixed inset-0 -z-10 opacity-[0.07]"
      />
      {/* The header sits on its own frosted pane so the wordmark keeps its
          exact brand colors and stays readable on any backdrop, the same way
          the cards do. */}
      <Glass
        variant="regular"
        role="banner"
        className={[
          'relative flex items-center justify-center rounded-[var(--radius-card)]',
          'px-4 py-3 shadow-[var(--shadow-1)]',
        ].join(' ')}
      >
        <div className="flex items-center gap-2">
          <LogoMark size={36} title="Twiggy" />
          <Wordmark withGenie className="text-xl" />
        </div>
        <div className="absolute right-3 top-1/2 -translate-y-1/2">
          {authed ? (
            <Button variant="primary" size="sm" onClick={() => navigate('/app')}>
              Open app
            </Button>
          ) : (
            <Button variant="secondary" size="sm" onClick={() => navigate('/auth')}>
              Sign in
            </Button>
          )}
        </div>
      </Glass>

      <Glass
        variant="regular"
        className={[
          'hero-card grid gap-8 rounded-[var(--radius-card)] p-8 md:grid-cols-2',
          'shadow-[var(--shadow-2)] md:items-center md:p-12',
        ].join(' ')}
      >
        <div className="flex flex-col items-start gap-5">
          <p className="text-xs font-bold uppercase tracking-[0.2em] text-[var(--brand-strong)]">
            Chat-first food ordering
          </p>
          <h1
            className={[
              'text-balance font-display text-4xl font-bold leading-tight',
              'text-[var(--text)] md:text-5xl',
            ].join(' ')}
          >
            Ask for dinner.{' '}
            <span className="italic text-[var(--brand-strong)]">Get dinner.</span>
          </h1>
          <p className="max-w-md text-sm opacity-80 md:text-base">
            Type or say a craving, a budget or an ingredient to avoid. Genie
            searches the full menu and never orders without your yes.
          </p>
          <div className="flex flex-wrap items-center gap-4">
            <Button variant="primary" size="lg" onClick={() => start()}>
              Chat with Genie
            </Button>
            {authed ? null : (
              <button
                type="button"
                className="min-h-11 text-sm font-medium underline"
                onClick={() => start()}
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
      </Glass>

      <section className="flex flex-col gap-4">
        <h2 className="font-display text-2xl font-bold text-[var(--text)]">
          Things you can ask
        </h2>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
          {REQUESTS.map((request) => (
            <Glass
              key={request.text}
              variant="regular"
              interactive
              className="request-card rounded-[var(--radius-card)] shadow-[var(--shadow-1)]"
            >
              <button
                type="button"
                onClick={() => start(request.text)}
                className={[
                  'relative flex min-h-32 w-full flex-col items-center',
                  'justify-center gap-3 rounded-[var(--radius-card)] p-5',
                  'text-center text-[var(--text)]',
                ].join(' ')}
              >
                <RequestIcon name={request.icon} size={32} />
                <span className="text-base font-semibold leading-snug">
                  {request.text}
                </span>
                <span
                  aria-hidden="true"
                  className="absolute right-3 top-3 text-[var(--brand-strong)]"
                >
                  →
                </span>
              </button>
            </Glass>
          ))}
        </div>
      </section>

      <section className="flex flex-col gap-4">
        <h2 className="font-display text-2xl font-bold text-[var(--text)]">
          Skip the signup
        </h2>
        <p className="max-w-2xl text-sm opacity-80">
          Pick a profile and land straight in the app with a fresh practice
          account. Your cart and orders belong to that account alone, and
          nothing is ever charged.
        </p>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {PERSONAS.map((persona) => (
            <Glass
              key={persona.id}
              variant="regular"
              className="rounded-[var(--radius-card)] p-5 shadow-[var(--shadow-1)]"
            >
              <div className="flex h-full flex-col items-start gap-3">
                <div className="flex items-center gap-3">
                  <span
                    aria-hidden="true"
                    className={[
                      'flex h-11 w-11 items-center justify-center rounded-full',
                      'text-lg font-bold text-white',
                    ].join(' ')}
                    style={{ backgroundColor: persona.accent }}
                  >
                    {persona.name.charAt(0)}
                  </span>
                  <div>
                    <p className="text-base font-semibold text-[var(--text)]">
                      {persona.name}
                    </p>
                    <p className="text-xs text-[var(--text-muted)]">{persona.city}</p>
                  </div>
                </div>
                <p className="flex-1 text-sm leading-snug text-[var(--text)]">
                  {persona.blurb}
                </p>
                <Button
                  variant="primary"
                  size="sm"
                  className="w-full"
                  disabled={pendingPersona !== null}
                  onClick={() => void tryPersona(persona)}
                >
                  {pendingPersona === persona.id
                    ? 'Creating account...'
                    : `Try as ${persona.name}`}
                </Button>
              </div>
            </Glass>
          ))}
        </div>
        {demoError ? (
          <p role="alert" className="text-sm text-[var(--color-allergen)]">
            {demoError}
          </p>
        ) : null}
      </section>

      <footer
        className={[
          'mt-auto flex flex-wrap items-center justify-between gap-3',
          'border-t border-black/10 pt-4',
          'text-xs text-[var(--text)]',
        ].join(' ')}
      >
        <div className="flex flex-wrap items-center gap-4">
          <span>English and Hinglish</span>
          <span>Diet and allergy filters</span>
          <span>Nothing ordered without your yes</span>
          <button
            type="button"
            className="underline"
            onClick={() => navigate('/status', { from: currentPath() })}
          >
            System status
          </button>
        </div>
        <span>Practice mode · No real orders or payments</span>
      </footer>

      {pendingPersona !== null ? (
        <BootWaitOverlay
          elapsedSeconds={elapsedSeconds}
          personaName={pendingName}
          onCancel={cancelPersona}
        />
      ) : null}
    </div>
  );
}
