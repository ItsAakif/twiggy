// Auth screens at '/auth': log in and create account. The token persists in
// localStorage so a reload keeps the session; the copy says so honestly.
// Signup collects the M1 profile fields (diet, allergens, city, budget,
// address) that the guardrails read on every write.
//
// Redesign (owner reference image 3): split-screen layout with a dark ink
// hero panel beside the form on desktop; below the md breakpoint the hero is
// not rendered and the form takes the full width. A back-home link returns to
// the landing page, the mode heading lives in this view as the h1, and a
// successful login or signup navigates to /app. All state and submit handlers
// are unchanged from the pre-redesign view; AuthForm and AuthHero are
// presentational only.

import { useEffect, useState, type FormEvent } from 'react';
import { catalogApi } from '../api/endpoints';
import { toApiError } from '../api/http';
import { AuthForm, type AuthMode } from '../components/auth/AuthForm';
import { AuthHero } from '../components/auth/AuthHero';
import { FadeIn } from '../components/Motion';
import { cn } from '../components/primitives/utils';
import { useAuth } from '../state/auth';
import type { CityView } from '../types';
import { useMediaQuery } from '../utils/useMediaQuery';
import { navigate } from '../utils/router';

export function AuthView() {
  const { login, signup } = useAuth();
  const [mode, setMode] = useState<AuthMode>('login');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [cities, setCities] = useState<CityView[]>([]);

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [diet, setDiet] = useState('nonveg');
  const [allergens, setAllergens] = useState<string[]>([]);
  const [city, setCity] = useState('');
  const [budget, setBudget] = useState('');
  const [addressLine, setAddressLine] = useState('');

  const isDesktop = useMediaQuery('(min-width: 768px)');

  useEffect(() => {
    catalogApi
      .cities()
      .then((response) => setCities(response.cities))
      .catch(() => setCities([]));
  }, []);

  async function onSubmit(event: FormEvent): Promise<void> {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (mode === 'login') {
        await login({ email, password });
      } else {
        await signup({
          email,
          password,
          display_name: displayName.trim() || null,
          diet,
          allergens,
          city: city || null,
          default_budget_inr: budget ? Number(budget) : null,
          address_line: addressLine.trim() || null,
        });
      }
      navigate('/app');
    } catch (cause) {
      setError(toApiError(cause).message);
    } finally {
      setBusy(false);
    }
  }

  function toggleAllergen(value: string): void {
    setAllergens((current) =>
      current.includes(value)
        ? current.filter((item) => item !== value)
        : [...current, value],
    );
  }

  function selectMode(next: AuthMode): void {
    setMode(next);
    setError(null);
  }

  return (
    <div className="min-h-screen">
      <FadeIn>
        <div
          data-testid="auth-layout"
          className={cn(
            'mx-auto grid min-h-screen w-full max-w-6xl',
            isDesktop && 'md:grid-cols-2',
          )}
        >
          {isDesktop ? <AuthHero /> : null}
          <div className="flex flex-col justify-center gap-6 p-6 md:p-10">
            <button
              type="button"
              className="min-h-11 self-start text-sm font-medium text-[var(--text-muted)] underline"
              onClick={() => navigate('/')}
            >
              ← Back to home
            </button>
            <h1 className="font-display text-3xl font-bold text-[var(--text)]">
              {mode === 'signup' ? 'Create account' : 'Log in'}
            </h1>
            <AuthForm
              mode={mode}
              busy={busy}
              error={error}
              cities={cities}
              email={email}
              password={password}
              displayName={displayName}
              diet={diet}
              allergens={allergens}
              city={city}
              budget={budget}
              addressLine={addressLine}
              onModeChange={selectMode}
              onSubmit={(event) => void onSubmit(event)}
              onEmailChange={setEmail}
              onPasswordChange={setPassword}
              onDisplayNameChange={setDisplayName}
              onDietChange={setDiet}
              onAllergenToggle={toggleAllergen}
              onCityChange={setCity}
              onBudgetChange={setBudget}
              onAddressLineChange={setAddressLine}
            />
            <p className="text-center text-xs text-[var(--text-muted)]">
              Practice ordering · No real payments or deliveries
            </p>
          </div>
        </div>
      </FadeIn>
    </div>
  );
}
