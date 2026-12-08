import type { Schemas } from '@forge/api-client';
import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';

import { forge } from '@/api/forge';
import { describeError } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button } from '@/components/Card';
import { Chips, Notice, NumberField, TextField } from '@/components/Form';
import { Screen } from '@/components/Screen';
import { parseNumber } from '@/lib/units';

type FoodState = Schemas['FoodCreate']['state'];
const FIELDS = [
  { key: 'energy_kcal', label: 'Energy', unit: 'kcal' },
  { key: 'protein_g', label: 'Protein', unit: 'g' },
  { key: 'carbs_g', label: 'Carbohydrate', unit: 'g' },
  { key: 'fat_g', label: 'Fat', unit: 'g' },
  { key: 'fibre_g', label: 'Fibre', unit: 'g' },
] as const;

export default function CustomFoodScreen() {
  const { barcode } = useLocalSearchParams<{ barcode?: string }>();
  const [name, setName] = useState('');
  const [state, setState] = useState<FoodState>('as_sold');
  const [values, setValues] = useState<Record<string, string>>({});
  const [servingLabel, setServingLabel] = useState('');
  const [servingGrams, setServingGrams] = useState('');
  const [error, setError] = useState<string | null>(null);

  async function save() {
    const n = Object.fromEntries(FIELDS.map((f) => [f.key, parseNumber(values[f.key] ?? '')]));
    if (name.trim().length < 2) return setError('Give the food a name.');
    if ([n.energy_kcal, n.protein_g, n.carbs_g, n.fat_g].some((v) => v == null)) {
      return setError('Energy, protein, carbohydrate and fat per 100 g are needed.');
    }
    const grams = parseNumber(servingGrams);
    try {
      await forge.createFood({
        name: name.trim(),
        state,
        barcode: barcode || undefined,
        per_100g: {
          energy_kcal: n.energy_kcal!,
          protein_g: n.protein_g!,
          carbs_g: n.carbs_g!,
          fat_g: n.fat_g!,
          fibre_g: n.fibre_g ?? undefined,
          other: {},
        },
        servings: servingLabel.trim() && grams ? [{ label: servingLabel.trim(), grams }] : [],
        allergen_tags: [],
      });
      router.back();
    } catch (caught) {
      setError(describeError(caught));
    }
  }

  return (
    <Screen eyebrow="Your foods" title="Create a food" onBack={() => router.back()}>
      <AppText tone="muted">Copy the values per 100 g from the label. Only you can see foods you create.</AppText>
      <TextField label="Name" value={name} onChangeText={setName} maxLength={160} />
      <Chips
        label="This is"
        options={[
          { value: 'as_sold', label: 'Packaged' },
          { value: 'raw', label: 'Raw' },
          { value: 'cooked', label: 'Cooked' },
        ]}
        value={state}
        onChange={(v) => v && setState(v)}
      />
      {FIELDS.map((f) => (
        <NumberField
          key={f.key}
          label={`${f.label} per 100 g`}
          unit={f.unit}
          optional={f.key === 'fibre_g'}
          value={values[f.key] ?? ''}
          onChangeText={(t) => setValues((v) => ({ ...v, [f.key]: t }))}
        />
      ))}
      <TextField label="Serving name" optional value={servingLabel} onChangeText={setServingLabel} placeholder="e.g. 1 bar, 1 cup" />
      <NumberField label="Serving weight" unit="g" optional value={servingGrams} onChangeText={setServingGrams} />
      {error ? <Notice tone="danger">{error}</Notice> : null}
      <Button label="Save food" onPress={() => void save()} />
    </Screen>
  );
}
