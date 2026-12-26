// Presentational auth form card for the redesign: the login/signup toggle,
// the fields for the active mode, the error slot and the submit button. All
// state and all submit logic stay in AuthView; this component only renders
// props and forwards events, so the auth data flow cannot drift.

import type { FormEvent } from 'react';
import { ALLERGENS, DIETS, type CityView } from '../../types';
import { dietLabel } from '../../utils/format';
import { Button, Card, Chip, Input, Select } from '../primitives';

export type AuthMode = 'login' | 'signup';

export interface AuthFormProps {
  mode: AuthMode;
  busy: boolean;
  error: string | null;
  cities: CityView[];
  email: string;
  password: string;
  displayName: string;
  diet: string;
  allergens: string[];
  city: string;
  budget: string;
  addressLine: string;
  onModeChange: (mode: AuthMode) => void;
  onSubmit: (event: FormEvent) => void;
  onEmailChange: (value: string) => void;
  onPasswordChange: (value: string) => void;
  onDisplayNameChange: (value: string) => void;
  onDietChange: (value: string) => void;
  onAllergenToggle: (value: string) => void;
  onCityChange: (value: string) => void;
  onBudgetChange: (value: string) => void;
  onAddressLineChange: (value: string) => void;
}

export function AuthForm(props: AuthFormProps) {
  const {
    mode,
    busy,
    error,
    cities,
    email,
    password,
    displayName,
    diet,
    allergens,
    city,
    budget,
    addressLine,
    onModeChange,
    onSubmit,
    onEmailChange,
    onPasswordChange,
    onDisplayNameChange,
    onDietChange,
    onAllergenToggle,
    onCityChange,
    onBudgetChange,
    onAddressLineChange,
  } = props;
  const signup = mode === 'signup';
  return (
    <Card className="flex flex-col gap-4 p-6">
      <div
        className="flex flex-wrap gap-2"
        role="group"
        aria-label="Choose log in or create account"
      >
        <Chip selected={!signup} onClick={() => onModeChange('login')}>
          Log in
        </Chip>
        <Chip selected={signup} onClick={() => onModeChange('signup')}>
          Create account
        </Chip>
      </div>
      <form className="flex flex-col gap-4" onSubmit={onSubmit}>
        <h2 className="text-xl font-semibold text-[var(--text)]">
          {signup ? 'Create account' : 'Log in'}
        </h2>
        <Input
          label="Email"
          type="email"
          required
          autoComplete="email"
          value={email}
          onChange={(event) => onEmailChange(event.target.value)}
        />
        <div className="flex flex-col gap-1">
          <Input
            label="Password"
            type="password"
            required
            minLength={signup ? 8 : 1}
            autoComplete={signup ? 'new-password' : 'current-password'}
            value={password}
            onChange={(event) => onPasswordChange(event.target.value)}
          />
          {signup ? (
            <p className="text-xs text-[var(--text-muted)]">
              At least 8 characters.
            </p>
          ) : null}
        </div>
        {signup ? (
          <>
            <Input
              label="Display name (optional)"
              value={displayName}
              maxLength={120}
              onChange={(event) => onDisplayNameChange(event.target.value)}
            />
            <Select
              label="Diet"
              value={diet}
              onChange={(event) => onDietChange(event.target.value)}
            >
              {DIETS.map((value) => (
                <option key={value} value={value}>
                  {dietLabel(value)}
                </option>
              ))}
            </Select>
            <div className="flex flex-col gap-2">
              <p className="text-sm font-medium text-[var(--text)]">
                Allergens to avoid
              </p>
              <div
                className="flex flex-wrap gap-2"
                role="group"
                aria-label="Allergens to avoid"
              >
                {ALLERGENS.map((value) => (
                  <Chip
                    key={value}
                    selected={allergens.includes(value)}
                    onClick={() => onAllergenToggle(value)}
                  >
                    {value.replace(/_/g, ' ')}
                  </Chip>
                ))}
              </div>
            </div>
            <Select
              label="City (optional)"
              value={city}
              onChange={(event) => onCityChange(event.target.value)}
            >
              <option value="">Any city</option>
              {cities.map((item) => (
                <option key={item.name} value={item.name}>
                  {item.name}
                </option>
              ))}
            </Select>
            <Input
              label="Default budget in INR (optional)"
              type="number"
              min={1}
              inputMode="numeric"
              value={budget}
              onChange={(event) => onBudgetChange(event.target.value)}
            />
            <Input
              label="Delivery address (optional)"
              value={addressLine}
              maxLength={240}
              onChange={(event) => onAddressLineChange(event.target.value)}
            />
          </>
        ) : null}
        {error ? (
          <p
            role="alert"
            className="text-sm font-medium text-[var(--color-nonveg)]"
          >
            {error}
          </p>
        ) : null}
        <Button type="submit" variant="primary" disabled={busy}>
          {busy ? 'Please wait...' : signup ? 'Create account' : 'Log in'}
        </Button>
        <p className="text-xs text-[var(--text-muted)]">
          Your session token stays in memory only. Reloading this page signs you
          out.
        </p>
      </form>
    </Card>
  );
}
