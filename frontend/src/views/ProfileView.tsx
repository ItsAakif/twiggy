// Profile view: the summary read from GET /api/auth/me plus an edit form for the
// mutable M1 fields. The guardrails read the stored row on the next request, so
// saving here changes what the agent and the server will enforce.
//
// Redesign: card-based summary and editor with diet and allergen chip groups.
// The load effect, the save handler and the PATCH payload are unchanged from
// the pre-redesign view; ProfileForm, DietChips and AllergenChips are
// presentational only.

import { useEffect, useState, type FormEvent } from 'react';
import { catalogApi } from '../api/endpoints';
import { toApiError } from '../api/http';
import { FadeIn } from '../components/Motion';
import { Badge, Card } from '../components/primitives';
import { ProfileForm } from '../components/profile/ProfileForm';
import { useAuth } from '../state/auth';
import type { CityView } from '../types';
import { dietLabel } from '../utils/format';
import { formatInr } from '../utils/money';

function dietTone(diet: string): 'veg' | 'nonveg' | 'info' {
  if (diet === 'nonveg') {
    return 'nonveg';
  }
  if (diet === 'veg' || diet === 'jain') {
    return 'veg';
  }
  return 'info';
}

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
    <section aria-label="Your profile" className="mx-auto w-full max-w-3xl p-4">
      <FadeIn>
        <div className="flex flex-col gap-6">
          <h1 className="text-2xl font-bold text-[var(--text)]">Your profile</h1>
          <Card className="flex flex-col gap-4 p-6">
            <h2 className="text-lg font-semibold text-[var(--text)]">Summary</h2>
            <dl className="grid grid-cols-1 gap-x-4 gap-y-2 sm:grid-cols-[160px_1fr]">
              <dt className="text-sm text-[var(--text-muted)]">Email</dt>
              <dd className="text-sm text-[var(--text)]">
                {profile.email ?? 'Eval account'}
              </dd>
              <dt className="text-sm text-[var(--text-muted)]">Display name</dt>
              <dd className="text-sm text-[var(--text)]">
                {profile.display_name ?? 'Not set'}
              </dd>
              <dt className="text-sm text-[var(--text-muted)]">Diet</dt>
              <dd className="text-sm text-[var(--text)]">
                <Badge tone={dietTone(profile.diet)}>
                  {dietLabel(profile.diet)}
                </Badge>
              </dd>
              <dt className="text-sm text-[var(--text-muted)]">
                Allergens to avoid
              </dt>
              <dd className="flex flex-wrap gap-1 text-sm text-[var(--text)]">
                {profile.allergens.length > 0 ? (
                  profile.allergens.map((item) => (
                    <Badge key={item} tone="warn">
                      {item.replace(/_/g, ' ')}
                    </Badge>
                  ))
                ) : (
                  <span>None set</span>
                )}
              </dd>
              <dt className="text-sm text-[var(--text-muted)]">City</dt>
              <dd className="text-sm text-[var(--text)]">
                {profile.city}
                {profile.city_resolution !== 'exact'
                  ? ` (${profile.city_resolution})`
                  : ''}
              </dd>
              <dt className="text-sm text-[var(--text-muted)]">
                Default budget (INR)
              </dt>
              <dd className="text-sm tabular-nums text-[var(--text)]">
                {profile.default_budget_inr !== null
                  ? formatInr(profile.default_budget_inr)
                  : 'Not set'}
              </dd>
              <dt className="text-sm text-[var(--text-muted)]">Address</dt>
              <dd className="text-sm text-[var(--text)]">
                {profile.address_line ?? 'Not set'}
              </dd>
            </dl>
          </Card>
          <ProfileForm
            displayName={displayName}
            diet={diet}
            allergens={allergens}
            city={city}
            cities={cities}
            budget={budget}
            addressLine={addressLine}
            busy={busy}
            error={error}
            saved={saved}
            onSubmit={(event) => void onSubmit(event)}
            onDisplayNameChange={setDisplayName}
            onDietChange={setDiet}
            onAllergensChange={setAllergens}
            onCityChange={setCity}
            onBudgetChange={setBudget}
            onAddressLineChange={setAddressLine}
          />
        </div>
      </FadeIn>
    </section>
  );
}
