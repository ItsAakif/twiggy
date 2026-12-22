// Auth screens: log in and create account. The token stays in memory only, so the
// copy says so honestly. Signup collects the M1 profile fields (diet, allergens,
// city, budget, address) that the guardrails read on every write.

import { useEffect, useState, type FormEvent } from 'react';
import { catalogApi } from '../api/endpoints';
import { toApiError } from '../api/http';
import { useAuth } from '../state/auth';
import { ALLERGENS, DIETS, type CityView } from '../types';
import { dietLabel } from '../utils/format';
import { Button, CheckboxField, ErrorText, SelectField, TextField } from '../components/ui';

type Mode = 'login' | 'signup';

export function AuthView() {
  const { login, signup } = useAuth();
  const [mode, setMode] = useState<Mode>('login');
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

  return (
    <div className="auth-view">
      <div>
        <h1 className="headline-lg">Twiggy Genie</h1>
        <p className="body-md muted">
          Order food by chat, with diet, allergen and budget rules enforced in code.
        </p>
      </div>

      <div className="chip-row" role="group" aria-label="Choose log in or create account">
        <Button
          variant={mode === 'login' ? 'primary' : 'secondary'}
          className="chip"
          aria-pressed={mode === 'login'}
          onClick={() => {
            setMode('login');
            setError(null);
          }}
        >
          Log in
        </Button>
        <Button
          variant={mode === 'signup' ? 'primary' : 'secondary'}
          className="chip"
          aria-pressed={mode === 'signup'}
          onClick={() => {
            setMode('signup');
            setError(null);
          }}
        >
          Create account
        </Button>
      </div>

      <form className="card auth-card" onSubmit={(event) => void onSubmit(event)}>
        <h2 className="headline-sm">{mode === 'login' ? 'Log in' : 'Create account'}</h2>

        <TextField
          label="Email"
          type="email"
          required
          autoComplete="email"
          value={email}
          onChange={(event) => setEmail(event.target.value)}
        />
        <TextField
          label="Password"
          type="password"
          required
          minLength={mode === 'signup' ? 8 : 1}
          autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
          hint={mode === 'signup' ? 'At least 8 characters.' : undefined}
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />

        {mode === 'signup' ? (
          <>
            <TextField
              label="Display name (optional)"
              value={displayName}
              maxLength={120}
              onChange={(event) => setDisplayName(event.target.value)}
            />
            <SelectField
              label="Diet"
              value={diet}
              onChange={(event) => setDiet(event.target.value)}
            >
              {DIETS.map((value) => (
                <option key={value} value={value}>
                  {dietLabel(value)}
                </option>
              ))}
            </SelectField>
            <fieldset className="field fieldset-reset">
              <legend className="field-label">Allergens to avoid</legend>
              <div className="chip-row">
                {ALLERGENS.map((value) => (
                  <CheckboxField
                    key={value}
                    label={value.replace(/_/g, ' ')}
                    checked={allergens.includes(value)}
                    onChange={() => toggleAllergen(value)}
                  />
                ))}
              </div>
            </fieldset>
            <SelectField
              label="City (optional)"
              value={city}
              onChange={(event) => setCity(event.target.value)}
            >
              <option value="">Any city</option>
              {cities.map((item) => (
                <option key={item.name} value={item.name}>
                  {item.name}
                </option>
              ))}
            </SelectField>
            <TextField
              label="Default budget in INR (optional)"
              type="number"
              min={1}
              inputMode="numeric"
              value={budget}
              onChange={(event) => setBudget(event.target.value)}
            />
            <TextField
              label="Delivery address (optional)"
              value={addressLine}
              maxLength={240}
              onChange={(event) => setAddressLine(event.target.value)}
            />
          </>
        ) : null}

        {error ? <ErrorText message={error} /> : null}

        <Button type="submit" variant="primary" disabled={busy}>
          {busy
            ? 'Please wait...'
            : mode === 'login'
              ? 'Log in'
              : 'Create account'}
        </Button>

        <p className="hint">
          Your session token stays in memory only. Reloading this page signs you out.
        </p>
      </form>
    </div>
  );
}
