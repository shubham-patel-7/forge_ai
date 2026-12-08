import { router, useLocalSearchParams } from 'expo-router';
import { useRef, useState } from 'react';
import { ActivityIndicator, Pressable } from 'react-native';

import { forge, type FoodSummary, type MealSlot, type SavedMeal } from '@/api/forge';
import { describeError } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Card } from '@/components/Card';
import { Chips, Notice, TextField } from '@/components/Form';
import { NavRow } from '@/components/NavRow';
import { Screen } from '@/components/Screen';
import { useLoad } from '@/lib/useLoad';
import { macroLine, SLOTS } from '@/nutrition/model';
import { logFood } from '@/nutrition/queue';
import { FoodRow } from '@/nutrition/ui';
import { useTheme } from '@/theme';

export default function AddFoodScreen() {
  const { colors } = useTheme();
  const params = useLocalSearchParams<{ slot?: MealSlot }>();
  const [slot, setSlot] = useState<MealSlot>(params.slot ?? 'lunch');
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<FoodSummary[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const start = useLoad(async () => {
    const [recent, meals] = await Promise.all([forge.recentFoods(), forge.savedMeals()]);
    return { recent, meals };
  });

  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const latest = useRef('');

  function onQuery(text: string) {
    setQuery(text);
    if (timer.current) clearTimeout(timer.current);
    const q = text.trim();
    latest.current = q;
    if (q.length < 2) {
      setResults(null);
      setSearching(false);
      return;
    }
    setSearching(true);
    timer.current = setTimeout(() => {
      forge.searchFoods(q).then(
        (page) => {
          if (latest.current !== q) return; // an older answer arriving late
          setResults(page.items);
          setSearching(false);
        },
        (e) => {
          setError(describeError(e));
          setSearching(false);
        },
      );
    }, 250);
  }

  const open = (food: FoodSummary) => router.push({ pathname: '/nutrition/food/[id]', params: { id: food.id, slot } });

  async function logMeal(meal: SavedMeal) {
    try {
      for (const item of meal.items) {
        await logFood({ meal_slot: slot, food_item_id: item.food_item_id, quantity_g: item.quantity_g, entry_method: 'saved_meal' });
      }
      router.back();
    } catch (caught) {
      setError(describeError(caught));
    }
  }

  return (
    <Screen eyebrow="Add food" title="What did you eat?" onBack={() => router.back()}>
      <Chips label="Meal" options={SLOTS} value={slot} onChange={(v) => v && setSlot(v)} />
      <TextField
        label="Search foods"
        value={query}
        onChangeText={onQuery}
        placeholder="e.g. rice cooked, paneer, banana"
        autoCorrect={false}
        returnKeyType="search"
      />
      {error ? <Notice tone="danger">{error}</Notice> : null}
      {searching ? <ActivityIndicator color={colors.textMuted} accessibilityLabel="Searching" /> : null}

      {results ? (
        <Card>
          {results.length === 0 ? (
            <AppText tone="muted">No match. Try another spelling, scan the barcode, or create the food yourself.</AppText>
          ) : null}
          {results.map((f) => (
            <FoodRow key={f.id} food={f} onPress={() => open(f)} />
          ))}
        </Card>
      ) : (
        <>
          <Card>
            <NavRow icon="barcode-outline" label="Scan a barcode" detail="Packaged foods, or type the number" onPress={() => router.push({ pathname: '/nutrition/scan', params: { slot } })} />
            <NavRow icon="create-outline" label="Create a food" detail="From a nutrition label" onPress={() => router.push('/nutrition/custom-food')} />
            <NavRow icon="book-outline" label="Log a recipe" detail="Your own dishes" onPress={() => router.push({ pathname: '/nutrition/recipe', params: { slot } })} />
          </Card>
          {start.data && start.data.recent.length > 0 ? (
            <Card>
              <AppText variant="label" tone="faint">
                Recent
              </AppText>
              {start.data.recent.map((r) => (
                <FoodRow key={r.food.id} food={r.food} detail={`last ${Math.round(r.last_quantity_g)} g`} onPress={() => open(r.food)} />
              ))}
            </Card>
          ) : null}
          {start.data && start.data.meals.length > 0 ? (
            <Card>
              <AppText variant="label" tone="faint">
                Saved meals
              </AppText>
              {start.data.meals.map((m) => (
                <Pressable key={m.id} accessibilityRole="button" onPress={() => void logMeal(m)} style={{ paddingVertical: 8 }}>
                  <AppText variant="bodyStrong">{m.name}</AppText>
                  <AppText variant="caption" tone="muted">
                    {m.items.map((i) => i.name).join(', ')} · {macroLine(m.totals)}
                  </AppText>
                </Pressable>
              ))}
            </Card>
          ) : null}
        </>
      )}
    </Screen>
  );
}
