import type { Schemas } from '@forge/api-client';
import { router } from 'expo-router';
import { useState } from 'react';
import { ActivityIndicator, Pressable, View } from 'react-native';

import { forge, localDate, type DietPlan, type DietPlanItem, type DietPlanRequest, type MealSlot } from '@/api/forge';
import { describeError } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button, Card, Pill, Row } from '@/components/Card';
import { Checkbox, Chips, Notice, NumberField } from '@/components/Form';
import { Screen } from '@/components/Screen';
import { words } from '@/features/training';
import { parseNumber } from '@/lib/units';
import { useLoad } from '@/lib/useLoad';
import { macroLine, SLOTS } from '@/nutrition/model';
import { logFood } from '@/nutrition/queue';
import { useTheme } from '@/theme';

const ALLERGENS: DietPlanRequest['allergens'] = ['dairy', 'egg', 'fish', 'gluten', 'nuts', 'peanuts', 'sesame', 'shellfish', 'soy'];
const RESTRICTIONS: { value: DietPlanRequest['restrictions'][number]; label: string }[] = [
  { value: 'no_beef', label: 'No beef' },
  { value: 'no_pork', label: 'No pork' },
  { value: 'halal', label: 'Halal (pork left out; certification not checked)' },
  { value: 'jain', label: 'Jain (no root vegetables, honey, meat, fish or egg)' },
];

const weekday = (start: string, offset: number) => {
  const d = new Date(`${start}T12:00:00`);
  d.setDate(d.getDate() + offset);
  return d.toLocaleDateString(undefined, { weekday: 'short' });
};

export default function PlanScreen() {
  const { colors } = useTheme();
  const { data, error, loading, reload } = useLoad(forge.dietPlan);
  const [plan, setPlan] = useState<DietPlan | null>(null);
  const [building, setBuilding] = useState(false);
  const current = plan ?? data;
  const showForm = building || (!loading && !current);

  return (
    <Screen eyebrow="Nutrition" title="Meal plan" onBack={() => router.back()}>
      {loading ? <ActivityIndicator color={colors.textMuted} accessibilityLabel="Loading" /> : null}
      {error ? <Notice tone="danger">{error}</Notice> : null}
      {showForm ? (
        <PlanForm
          onMade={(p) => {
            setPlan(p);
            setBuilding(false);
          }}
        />
      ) : null}
      {current && !showForm ? (
        <PlanView
          plan={current}
          onChange={setPlan}
          onRebuild={() => setBuilding(true)}
          onActivated={async (p) => {
            setPlan(p);
            await reload();
          }}
        />
      ) : null}
    </Screen>
  );
}

function PlanForm({ onMade }: { onMade: (plan: DietPlan) => void }) {
  const [meals, setMeals] = useState<number | null>(3);
  const [allergens, setAllergens] = useState<DietPlanRequest['allergens']>([]);
  const [restrictions, setRestrictions] = useState<DietPlanRequest['restrictions']>([]);
  const [budget, setBudget] = useState<'low' | 'medium' | 'high' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [making, setMaking] = useState(false);
  const toggle = <T,>(list: T[], value: T) => (list.includes(value) ? list.filter((v) => v !== value) : [...list, value]);

  async function make() {
    setMaking(true);
    setError(null);
    try {
      onMade(
        await forge.generatePlan({
          week_start: localDate(),
          meals_per_day: meals ?? 3,
          allergens,
          restrictions,
          budget_level: budget ?? undefined,
          dislikes: [],
        }),
      );
    } catch (caught) {
      setError(describeError(caught));
    } finally {
      setMaking(false);
    }
  }

  return (
    <Card>
      <AppText tone="muted">
        A week of meals built for your targets and your profile&apos;s diet type. Allergens and restrictions are never
        relaxed to hit a number.
      </AppText>
      <Chips label="Meals a day" options={[2, 3, 4, 5].map((n) => ({ value: n, label: `${n}` }))} value={meals} onChange={setMeals} />
      <AppText variant="label" tone="muted">
        Leave out (allergies)
      </AppText>
      {ALLERGENS.map((a) => (
        <Checkbox key={a} checked={allergens.includes(a)} onChange={() => setAllergens((l) => toggle(l, a))} accessibilityLabel={a}>
          <AppText>{words(a)}</AppText>
        </Checkbox>
      ))}
      <AppText variant="label" tone="muted">
        Restrictions
      </AppText>
      {RESTRICTIONS.map((r) => (
        <Checkbox key={r.value} checked={restrictions.includes(r.value)} onChange={() => setRestrictions((l) => toggle(l, r.value))} accessibilityLabel={r.label}>
          <AppText>{r.label}</AppText>
        </Checkbox>
      ))}
      <Chips
        label="Budget"
        optional
        options={[
          { value: 'low', label: 'Low' },
          { value: 'medium', label: 'Medium' },
          { value: 'high', label: 'High' },
        ]}
        value={budget}
        onChange={setBudget}
      />
      {error ? <Notice tone="danger">{error}</Notice> : null}
      <Button label={making ? 'Building…' : 'Build my week'} onPress={() => void make()} disabled={making} />
    </Card>
  );
}

function PlanView({
  plan,
  onChange,
  onRebuild,
  onActivated,
}: {
  plan: DietPlan;
  onChange: (p: DietPlan) => void;
  onRebuild: () => void;
  onActivated: (p: DietPlan) => Promise<void>;
}) {
  const { space } = useTheme();
  const [dayIndex, setDayIndex] = useState<number | null>(0);
  const [editing, setEditing] = useState<DietPlanItem | null>(null);
  const [shopping, setShopping] = useState<Schemas['ShoppingItem'][] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const day = plan.days[dayIndex ?? 0];
  const meals = plan.meals.filter((m) => m.day_index === (dayIndex ?? 0));

  async function act(run: () => Promise<unknown>) {
    setError(null);
    try {
      await run();
    } catch (caught) {
      setError(describeError(caught));
    }
  }

  const logMeal = (meal: (typeof meals)[number]) =>
    act(async () => {
      const slot = (SLOTS.find((s) => s.value === meal.meal_slot)?.value ?? 'snack') as MealSlot;
      for (const item of meal.items) {
        await logFood({ meal_slot: slot, food_item_id: item.food_item_id, quantity_g: item.quantity_g, entry_method: 'plan' });
      }
      router.push('/nutrition/log');
    });

  return (
    <>
      <View style={{ flexDirection: 'row', gap: space.sm, alignItems: 'center' }}>
        <Pill label={words(plan.status)} tone={plan.status === 'active' ? 'success' : 'neutral'} />
        <AppText variant="caption" tone="muted">
          Week from {plan.week_start}
        </AppText>
      </View>
      {error ? <Notice tone="danger">{error}</Notice> : null}
      {plan.notes.map((n) => (
        <Notice key={n} tone={n.startsWith('Some days') || n.startsWith('No food') ? 'warning' : 'info'}>
          {n}
        </Notice>
      ))}
      <Chips
        label="Day"
        options={plan.days.map((d) => ({ value: d.day_index, label: weekday(plan.week_start, d.day_index) }))}
        value={dayIndex}
        onChange={(v) => setDayIndex(v ?? 0)}
      />
      {day ? (
        <Card>
          <Row label="Planned" value={macroLine(day.totals)} />
          <Row label="Target" value={macroLine(day.target)} />
          {!day.within_tolerance ? (
            <AppText variant="caption" tone="warning">
              This day is outside the tolerance for your targets.
            </AppText>
          ) : null}
        </Card>
      ) : null}

      {meals.map((m) => (
        <Card key={`${m.day_index}-${m.position}`}>
          <AppText variant="label" tone="faint">
            {words(m.meal_slot)} · {Math.round(m.totals.calories_kcal)} kcal
          </AppText>
          {m.items.map((item) => (
            <Pressable key={item.id} accessibilityRole="button" accessibilityHint="Swap or change the portion" onPress={() => setEditing(item)} style={{ paddingVertical: space.xs }}>
              <AppText variant="bodyStrong">{item.name}</AppText>
              <AppText variant="caption" tone="muted">
                {item.household_measure ? `${item.household_measure} · ` : ''}
                {Math.round(item.quantity_g)} g {item.state === 'as_sold' ? '' : item.state} · {Math.round(item.nutrients.calories_kcal)} kcal · P{' '}
                {Math.round(item.nutrients.protein_g)} g
              </AppText>
            </Pressable>
          ))}
          {editing && m.items.some((i) => i.id === editing.id) ? (
            <ItemEditor plan={plan} item={editing} onDone={(p) => { if (p) onChange(p); setEditing(null); }} />
          ) : null}
          <Button label="Log this meal" variant="secondary" onPress={() => void logMeal(m)} />
        </Card>
      ))}

      {plan.status === 'proposed' ? (
        <Button label="Use this plan" onPress={() => void act(async () => onActivated(await forge.activatePlan(plan.id)))} />
      ) : null}
      <Button label="Build a new plan" variant="secondary" onPress={onRebuild} />

      <Card>
        <AppText variant="label" tone="faint">
          Shopping list for the week
        </AppText>
        {shopping ? (
          shopping.map((s) => (
            <Row key={s.food_item_id} label={`${s.name}${s.converted_from_cooked ? ' (bought raw)' : ''}`} value={`${s.total_g} g`} />
          ))
        ) : (
          <Button label="Show shopping list" variant="secondary" onPress={() => void act(async () => setShopping(await forge.shoppingList(plan.id)))} />
        )}
        {shopping?.some((s) => s.converted_from_cooked) ? (
          <AppText variant="caption" tone="faint">
            Foods planned cooked are listed by raw weight, converted with each food&apos;s cooking yield.
          </AppText>
        ) : null}
      </Card>
    </>
  );
}

function ItemEditor({ plan, item, onDone }: { plan: DietPlan; item: DietPlanItem; onDone: (p: DietPlan | null) => void }) {
  const { data: swaps } = useLoad(() => forge.swaps(plan.id, item.id));
  const [grams, setGrams] = useState(String(Math.round(item.quantity_g)));
  const [error, setError] = useState<string | null>(null);

  async function edit(body: Schemas['DietPlanItemUpdate']) {
    try {
      onDone(await forge.editPlanItem(plan.id, item.id, body));
    } catch (caught) {
      setError(describeError(caught));
    }
  }

  return (
    <Card>
      {error ? <Notice tone="danger">{error}</Notice> : null}
      <NumberField label={`Portion of ${item.name}`} unit="g" value={grams} onChangeText={setGrams} />
      <Button label="Save portion" onPress={() => void edit({ quantity_g: parseNumber(grams) ?? item.quantity_g })} />
      <AppText variant="label" tone="faint">
        Swap for (same calories)
      </AppText>
      {swaps === null ? <AppText tone="muted">Loading…</AppText> : null}
      {swaps?.length === 0 ? <AppText tone="muted">Nothing else fits this part of the meal with your filters.</AppText> : null}
      {swaps?.map((s) => (
        <Pressable key={s.food_item_id} accessibilityRole="button" onPress={() => void edit({ food_item_id: s.food_item_id, quantity_g: s.quantity_g })} style={{ paddingVertical: 6 }}>
          <AppText variant="bodyStrong">{s.name}</AppText>
          <AppText variant="caption" tone="muted">
            {Math.round(s.quantity_g)} g · {macroLine(s.nutrients)}
          </AppText>
        </Pressable>
      ))}
      <Button label="Cancel" variant="secondary" onPress={() => onDone(null)} />
    </Card>
  );
}
