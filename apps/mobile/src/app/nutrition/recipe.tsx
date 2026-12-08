import { router, useLocalSearchParams } from 'expo-router';
import { useState } from 'react';
import { Pressable, View } from 'react-native';

import { forge, type FoodSummary, type MealSlot, type Recipe } from '@/api/forge';
import { describeError } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button, Card } from '@/components/Card';
import { Notice, NumberField, TextField } from '@/components/Form';
import { NavRow } from '@/components/NavRow';
import { Screen } from '@/components/Screen';
import { parseNumber } from '@/lib/units';
import { useLoad } from '@/lib/useLoad';
import { macroLine, slotForHour, slotLabel } from '@/nutrition/model';
import { logFood } from '@/nutrition/queue';
import { FoodRow } from '@/nutrition/ui';
import { useTheme } from '@/theme';

interface Part {
  food: FoodSummary;
  grams: string;
}

export default function RecipeScreen() {
  const { space } = useTheme();
  const params = useLocalSearchParams<{ slot?: MealSlot }>();
  const slot = params.slot ?? slotForHour(new Date().getHours());
  const recipes = useLoad(forge.recipes);
  const [name, setName] = useState('');
  const [servings, setServings] = useState('2');
  const [cooked, setCooked] = useState('');
  const [parts, setParts] = useState<Part[]>([]);
  const [query, setQuery] = useState('');
  const [found, setFound] = useState<FoodSummary[]>([]);
  const [error, setError] = useState<string | null>(null);

  async function search(q: string) {
    setQuery(q);
    if (q.trim().length < 2) return setFound([]);
    try {
      setFound((await forge.searchFoods(q.trim())).items.slice(0, 6));
    } catch (caught) {
      setError(describeError(caught));
    }
  }

  async function logRecipe(r: Recipe) {
    // Grams eaten: the cooked weight per serving when known, else the ingredients' weight per serving.
    const total = r.cooked_weight_g ?? r.ingredients.reduce((sum, i) => sum + i.quantity_g, 0);
    try {
      await logFood({
        meal_slot: slot,
        recipe_id: r.id,
        serving_count: 1,
        quantity_g: Math.round((total / r.servings) * 10) / 10,
        entry_method: 'recipe',
      });
      router.dismissTo('/nutrition/log');
    } catch (caught) {
      setError(describeError(caught));
    }
  }

  async function save() {
    const count = parseNumber(servings);
    const ingredients = parts.map((p) => ({ food_item_id: p.food.id, quantity_g: parseNumber(p.grams) ?? 0 }));
    if (name.trim().length < 2 || !count || ingredients.length === 0 || ingredients.some((i) => i.quantity_g <= 0)) {
      return setError('Add a name, the number of servings and at least one ingredient with grams.');
    }
    try {
      await forge.createRecipe({
        name: name.trim(),
        servings: Math.round(count),
        cooked_weight_g: parseNumber(cooked) ?? undefined,
        ingredients,
      });
      setName('');
      setParts([]);
      setCooked('');
      setError(null);
      await recipes.reload();
    } catch (caught) {
      setError(describeError(caught));
    }
  }

  return (
    <Screen eyebrow="Your foods" title="Recipes" onBack={() => router.back()}>
      {error ? <Notice tone="danger">{error}</Notice> : null}
      {recipes.data && recipes.data.length > 0 ? (
        <Card>
          <AppText variant="label" tone="faint">
            Tap to log one serving to {slotLabel(slot).toLowerCase()}
          </AppText>
          {recipes.data.map((r) => (
            <Pressable key={r.id} accessibilityRole="button" onPress={() => void logRecipe(r)} style={{ paddingVertical: space.sm }}>
              <AppText variant="bodyStrong">{r.name}</AppText>
              <AppText variant="caption" tone="muted">
                Per serving: {macroLine(r.per_serving)}
              </AppText>
            </Pressable>
          ))}
        </Card>
      ) : null}

      <Card>
        <AppText variant="label" tone="faint">
          New recipe
        </AppText>
        <TextField label="Name" value={name} onChangeText={setName} maxLength={160} />
        <NumberField label="Servings it makes" value={servings} onChangeText={setServings} />
        <NumberField
          label="Cooked weight of the whole dish"
          unit="g"
          optional
          hint="Weigh the pot's contents to log by grams later"
          value={cooked}
          onChangeText={setCooked}
        />
        {parts.map((p, i) => (
          <View key={`${p.food.id}-${i}`} style={{ flexDirection: 'row', gap: space.sm, alignItems: 'flex-end' }}>
            <View style={{ flex: 1 }}>
              <NumberField
                label={`${p.food.name} (${p.food.state === 'as_sold' ? 'packaged' : p.food.state})`}
                unit="g"
                value={p.grams}
                onChangeText={(t) => setParts((all) => all.map((q, j) => (j === i ? { ...q, grams: t } : q)))}
              />
            </View>
            <Pressable accessibilityRole="button" accessibilityLabel={`Remove ${p.food.name}`} onPress={() => setParts((all) => all.filter((_, j) => j !== i))} style={{ padding: space.md }}>
              <AppText tone="danger">Remove</AppText>
            </Pressable>
          </View>
        ))}
        <TextField label="Add an ingredient" value={query} onChangeText={(t) => void search(t)} placeholder="Weigh raw when you can" />
        {found.map((f) => (
          <FoodRow
            key={f.id}
            food={f}
            onPress={() => {
              setParts((all) => [...all, { food: f, grams: '100' }]);
              setFound([]);
              setQuery('');
            }}
          />
        ))}
        <Button label="Save recipe" onPress={() => void save()} />
      </Card>
      <NavRow icon="create-outline" label="Create a food" detail="From a nutrition label" onPress={() => router.push('/nutrition/custom-food')} />
    </Screen>
  );
}
