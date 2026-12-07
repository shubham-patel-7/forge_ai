import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { ActivityIndicator } from 'react-native';

import { forge, type MealSlot } from '@/api/forge';
import { describeError } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button, Card, Pill, Row } from '@/components/Card';
import { Chips, Notice, NumberField } from '@/components/Form';
import { Screen } from '@/components/Screen';
import { parseNumber } from '@/lib/units';
import { useLoad } from '@/lib/useLoad';
import { gramsFor, SLOTS } from '@/nutrition/model';
import { logFood } from '@/nutrition/queue';
import { useTheme } from '@/theme';

const GRAMS = 'grams';

export default function FoodAmountScreen() {
  const { colors } = useTheme();
  const params = useLocalSearchParams<{ id: string; slot?: MealSlot; method?: 'barcode' }>();
  const { data: food, error } = useLoad(() => forge.food(params.id));
  const [slot, setSlot] = useState<MealSlot>(params.slot ?? 'lunch');
  const [unit, setUnit] = useState<string | null>(null);
  const [typed, setAmount] = useState<string | null>(null); // null: the chosen measure's default
  const [problem, setProblem] = useState<string | null>(null);

  if (!food) {
    return (
      <Screen eyebrow="Food" title="Amount" onBack={() => router.back()}>
        {error ? <Notice tone="danger">{error}</Notice> : <ActivityIndicator color={colors.textMuted} accessibilityLabel="Loading" />}
      </Screen>
    );
  }

  const servings = food.servings;
  const chosen = unit ?? (servings.find((s) => s.is_default) ? servings.findIndex((s) => s.is_default).toString() : GRAMS);
  const serving = chosen === GRAMS ? null : (servings[Number(chosen)] ?? null);
  const amount = typed ?? (serving ? '1' : '100');
  const value = parseNumber(amount);
  const grams = gramsFor(serving, value, value);
  const kcal = grams ? (food.per_100g.energy_kcal * grams) / 100 : null;

  async function save() {
    if (!grams || !food) return setProblem('Enter an amount.');
    try {
      await logFood({
        meal_slot: slot,
        food_item_id: food.id,
        serving_id: serving?.id ?? undefined,
        serving_count: serving ? (value ?? undefined) : undefined,
        quantity_g: grams,
        entry_method: params.method ?? 'search',
      });
      router.dismissTo('/nutrition/log');
    } catch (caught) {
      setProblem(describeError(caught));
    }
  }

  return (
    <Screen eyebrow={food.state === 'as_sold' ? 'Packaged' : food.state} title={food.name} onBack={() => router.back()}>
      <Chips label="Meal" options={SLOTS} value={slot} onChange={(v) => v && setSlot(v)} />
      <Chips
        label="Measure"
        options={[
          ...servings.map((s, i) => ({ value: i.toString(), label: `${s.label} (${Math.round(s.grams)} g)` })),
          { value: GRAMS, label: 'Grams' },
        ]}
        value={chosen}
        onChange={(v) => {
          setUnit(v);
          setAmount(null);
        }}
      />
      <NumberField label={serving ? `How many ${serving.label}` : 'Amount'} unit={serving ? undefined : 'g'} value={amount} onChangeText={setAmount} />
      {serving?.is_draft ? (
        <AppText variant="caption" tone="faint">
          This household measure is a FORGE estimate awaiting dietitian review. Grams are more accurate.
        </AppText>
      ) : null}
      {problem ? <Notice tone="danger">{problem}</Notice> : null}

      <Card>
        <Row label="Amount" value={grams ? `${grams} g` : '–'} />
        <Row label="Energy, about" value={kcal != null ? `${Math.round(kcal)} kcal` : '–'} />
        <AppText variant="caption" tone="muted">
          Per 100 g: {Math.round(food.per_100g.energy_kcal)} kcal · P {food.per_100g.protein_g} g · C {food.per_100g.carbs_g} g · F{' '}
          {food.per_100g.fat_g} g
        </AppText>
        {food.state !== 'as_sold' ? <Pill label={`Values for ${food.state} food`} tone={food.state === 'raw' ? 'estimate' : 'neutral'} /> : null}
        {food.energy_mismatch_flag ? (
          <AppText variant="caption" tone="warning">
            The listed energy differs from what protein, carbs and fat add up to. Shown as published.
          </AppText>
        ) : null}
        {food.attribution ? (
          <AppText variant="caption" tone="faint">
            {food.attribution}
          </AppText>
        ) : null}
      </Card>
      <Button label="Log it" onPress={() => void save()} disabled={!grams} />
    </Screen>
  );
}
