// Profile view: the summary read from GET /api/auth/me plus an edit form for the
// mutable M1 fields. The guardrails read the stored row on the next request, so
// saving here changes what the agent and the server will enforce.

import { useEffect, useState, type FormEvent } from 'react';
import { catalogApi } from '../api/endpoints';
import { toApiError } from '../api/http';
import { Button, CheckboxField, ErrorText, SelectField, TextField } from '../components/ui';
import { useAuth } from '../state/auth';
import { ALLERGENS, DIETS, type CityView } from '../types';
import { dietLabel } from '../utils/format';
import { formatInr } from '../utils/money';

export function ProfileView() {
  const { profile, saveProfile } = useAuth();
  const [cities, setCities] = useState<CityView[]>([]);
  const [displayName, setDisplayName] = useState('');
  const [diet, setDiet] = useState('nonveg');
  const [allergens, setAllergens] = useState<string[]>([]);
  const [city, setCity] = useState('');
  const [budget, setBudget] = useState('');
  const [addressLine, setAddressLine] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    catalogApi
      .cities()
      .then((response) => setCities(response.cities))
      .catch(() => setCities([]));
  }, []);

  useEffect(() => {
    if (!profile) {
      return;
    }
    setDisplayName(profile.display_name ?? '');
    setDiet(profile.diet);
    setAllergens(profile.allergens);
    setCity(profile.city);
    setBudget(profile.default_budget_inr !== null ? String(profile.default_budget_inr) : '');
    setAddressLine(profile.address_line ?? '');
  }, [profile]);

  if (!profile) {
    return null;
  }

  function toggleAllergen(value: string): void {
    setAllergens((current) =>
      current.includes(value)
        ? current.filter((item) => item !== value)
        : [...current, value],
    );
  }

  async function onSubmit(event: FormEvent): Promise<void> {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      // The backend rejects an explicit null for NOT NULL profile columns (city,
      // diet, allergens, lat, lng), so empty values are omitted from the PATCH
      // body instead of sent as null; omitting keeps the stored value.
      await saveProfile({
        display_name: displayName.trim() || null,
        diet,
        allergens,
        ...(city ? { city } : {}),
        default_budget_inr: budget ? Number(budget) : null,
        address_line: addressLine.trim() || null,
      });
      setSaved(true);
    } catch (cause) {
      setError(toApiError(cause).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="profile-view" aria-label="Your profile">
      <h1 className="headline-md">Your profile</h1>

      <div className="card">
        <dl className="summary-list">
          <dt>Email</dt>
          <dd>{profile.email ?? 'Eval account'}</dd>
          <dt>Display name</dt>
          <dd>{profile.display_name ?? 'Not set'}</dd>
          <dt>Diet</dt>
          <dd>{dietLabel(profile.diet)}</dd>
          <dt>Allergens to avoid</dt>
          <dd>
            {profile.allergens.length > 0
              ? profile.allergens.map((item) => item.replace(/_/g, ' ')).join(', ')
              : 'None set'}
          </dd>
          <dt>City</dt>
          <dd>
            {profile.city}
            {profile.city_resolution !== 'exact' ? ` (${profile.city_resolution})` : ''}
          </dd>
          <dt>Default budget (INR)</dt>
          <dd className="tnum">
            {profile.default_budget_inr !== null
              ? formatInr(profile.default_budget_inr)
              : 'Not set'}
          </dd>
          <dt>Address</dt>
          <dd>{profile.address_line ?? 'Not set'}</dd>
        </dl>
      </div>

      <form className="card form-stack" onSubmit={(event) => void onSubmit(event)}>
        <h2 className="headline-sm">Edit profile</h2>

        <TextField
          label="Display name"
          value={displayName}
          maxLength={120}
          onChange={(event) => setDisplayName(event.target.value)}
        />

        <SelectField label="Diet" value={diet} onChange={(event) => setDiet(event.target.value)}>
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

        <SelectField label="City" value={city} onChange={(event) => setCity(event.target.value)}>
          {/* City is a NOT NULL profile column, so there is no "any city" option
              here; the stored city is always one of the choices. */}
          {city && !cities.some((item) => item.name === city) ? (
            <option value={city}>{city}</option>
          ) : null}
          {cities.map((item) => (
            <option key={item.name} value={item.name}>
              {item.name}
            </option>
          ))}
        </SelectField>

        <TextField
          label="Default budget in INR"
          type="number"
          min={1}
          inputMode="numeric"
          value={budget}
          onChange={(event) => setBudget(event.target.value)}
        />

        <TextField
          label="Delivery address"
          value={addressLine}
          maxLength={240}
          onChange={(event) => setAddressLine(event.target.value)}
        />

        {error ? <ErrorText message={error} /> : null}
        {saved ? <p className="hint">Profile saved. New searches and orders use it.</p> : null}

        <div>
          <Button type="submit" variant="primary" disabled={busy}>
            {busy ? 'Saving...' : 'Save profile'}
          </Button>
        </div>
      </form>
    </section>
  );
}
