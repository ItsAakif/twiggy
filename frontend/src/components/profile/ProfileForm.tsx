// Presentational profile edit form for the redesign: a card-wrapped form with
// the diet and allergen chip groups, the city select and the budget input. All
// state and the save handler stay in ProfileView; this component renders props
// and forwards events only, so the PATCH payload shape cannot drift.

import type { FormEvent } from 'react';
import { ALLERGENS, DIETS, type CityView } from '../../types';
import { dietLabel } from '../../utils/format';
import { Button, Card, Input, Select } from '../primitives';
import { AllergenChips } from './AllergenChips';
import { DietChips, type ChipOption } from './DietChips';

const DIET_OPTIONS: ChipOption[] = DIETS.map((value) => ({
  value,
  label: dietLabel(value),
}));

const ALLERGEN_OPTIONS: ChipOption[] = ALLERGENS.map((value) => ({
  value,
  label: value.replace(/_/g, ' '),
}));

export interface ProfileFormProps {
  displayName: string;
  diet: string;
  allergens: string[];
  city: string;
  cities: CityView[];
  budget: string;
  addressLine: string;
  busy: boolean;
  error: string | null;
  saved: boolean;
  onSubmit: (event: FormEvent) => void;
  onDisplayNameChange: (value: string) => void;
  onDietChange: (value: string) => void;
  onAllergensChange: (value: string[]) => void;
  onCityChange: (value: string) => void;
  onBudgetChange: (value: string) => void;
  onAddressLineChange: (value: string) => void;
}

export function ProfileForm(props: ProfileFormProps) {
  const {
    displayName,
    diet,
    allergens,
    city,
    cities,
    budget,
    addressLine,
    busy,
    error,
    saved,
    onSubmit,
    onDisplayNameChange,
    onDietChange,
    onAllergensChange,
    onCityChange,
    onBudgetChange,
    onAddressLineChange,
  } = props;
  return (
    <Card className="flex flex-col gap-4 p-6">
      <h2 className="text-xl font-semibold text-[var(--text)]">Edit profile</h2>
      <form className="flex flex-col gap-4" onSubmit={onSubmit}>
        <Input
          label="Display name"
          value={displayName}
          maxLength={120}
          onChange={(event) => onDisplayNameChange(event.target.value)}
        />
        <div className="flex flex-col gap-2">
          <p className="text-sm font-medium text-[var(--text)]">Diet</p>
          <DietChips value={diet} onChange={onDietChange} options={DIET_OPTIONS} />
        </div>
        <div className="flex flex-col gap-2">
          <p className="text-sm font-medium text-[var(--text)]">
            Allergens to avoid
          </p>
          <AllergenChips
            value={allergens}
            onChange={onAllergensChange}
            options={ALLERGEN_OPTIONS}
          />
        </div>
        <Select
          label="City"
          value={city}
          onChange={(event) => onCityChange(event.target.value)}
        >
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
        </Select>
        <Input
          label="Default budget in INR"
          type="number"
          min={1}
          inputMode="numeric"
          value={budget}
          onChange={(event) => onBudgetChange(event.target.value)}
        />
        <Input
          label="Delivery address"
          value={addressLine}
          maxLength={240}
          onChange={(event) => onAddressLineChange(event.target.value)}
        />
        {error ? (
          <p
            role="alert"
            className="text-sm font-medium text-[var(--color-nonveg)]"
          >
            {error}
          </p>
        ) : null}
        {saved ? (
          <p className="text-sm text-[var(--color-rating)]">
            Profile saved. New searches and orders use it.
          </p>
        ) : null}
        <div>
          <Button type="submit" variant="primary" disabled={busy}>
            {busy ? 'Saving...' : 'Save profile'}
          </Button>
        </div>
      </form>
    </Card>
  );
}
