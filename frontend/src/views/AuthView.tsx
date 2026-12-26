// Auth screens: log in and create account. The token stays in memory only, so the
// copy says so honestly. Signup collects the M1 profile fields (diet, allergens,
// city, budget, address) that the guardrails read on every write.
//
// Redesign: split-screen layout with the AuthHero illustration panel beside the
// form card on desktop; below the md breakpoint the hero is not rendered and the
// form takes the full width. All state and submit handlers are unchanged from
// the pre-redesign view; AuthForm and AuthHero are presentational only.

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
    <div className="min-h-screen bg-[var(--surface-muted)]">
      <FadeIn>
        <div
          data-testid="auth-layout"
          className={cn(
            'mx-auto grid min-h-screen w-full max-w-6xl gap-8 p-4 md:p-8',
            isDesktop && 'md:grid-cols-2 md:items-center',
          )}
        >
          {isDesktop ? <AuthHero /> : null}
          <div className="flex flex-col justify-center gap-6">
            <div className="flex flex-col gap-2">
              <h1 className="text-3xl font-bold text-[var(--text)]">
                Twiggy Genie
              </h1>
              <p className="text-base text-[var(--text-muted)]">
                Order food by chat, with diet, allergen and budget rules
                enforced in code.
              </p>
            </div>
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
          </div>
        </div>
      </FadeIn>
    </div>
  );
}
