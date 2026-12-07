import { Pressable, View } from 'react-native';

import type { FoodSummary, MacroTargets } from '@/api/forge';
import { AppText } from '@/components/AppText';
import { Pill } from '@/components/Card';
import { useTheme } from '@/theme';

import { share } from './model';

const ROWS: { key: keyof MacroTargets; label: string; unit: string }[] = [
  { key: 'calories_kcal', label: 'Calories', unit: 'kcal' },
  { key: 'protein_g', label: 'Protein', unit: 'g' },
  { key: 'carbs_g', label: 'Carbs', unit: 'g' },
  { key: 'fat_g', label: 'Fat', unit: 'g' },
];

/** Eaten against target for each macro. Text carries the numbers; the bar is a visual aid. */
export function MacroBars({ eaten, target }: { eaten: MacroTargets; target: MacroTargets }) {
  const { colors, radius, space } = useTheme();
  return (
    <View style={{ gap: space.md }}>
      {ROWS.map(({ key, label, unit }) => {
        const got = Number(eaten[key] ?? 0);
        const goal = Number(target[key] ?? 0);
        const over = got > goal * 1.1;
        return (
          <View key={key} style={{ gap: space.xs }} accessibilityLabel={`${label}: ${Math.round(got)} of ${Math.round(goal)} ${unit}`}>
            <View style={{ flexDirection: 'row', justifyContent: 'space-between' }}>
              <AppText>{label}</AppText>
              <AppText variant="bodyStrong" style={{ fontVariant: ['tabular-nums'] }}>
                {Math.round(got)} / {Math.round(goal)} {unit}
              </AppText>
            </View>
            <View style={{ height: 8, borderRadius: radius.pill, backgroundColor: colors.surfaceRaised, overflow: 'hidden' }}>
              <View
                style={{
                  width: `${Math.min(1, share(got, goal)) * 100}%`,
                  height: 8,
                  borderRadius: radius.pill,
                  backgroundColor: over ? colors.warning : colors.accent,
                }}
              />
            </View>
          </View>
        );
      })}
    </View>
  );
}

/** One food in a list. Raw, cooked and packaged are always shown: they are different foods. */
export function FoodRow({ food, detail, onPress }: { food: FoodSummary; detail?: string; onPress: () => void }) {
  const { space, touchTarget } = useTheme();
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${food.name}, ${food.state}, ${Math.round(food.energy_kcal_100g)} kcal per 100 g`}
      onPress={onPress}
      style={({ pressed }) => ({ minHeight: touchTarget, paddingVertical: space.sm, gap: space.xs, opacity: pressed ? 0.6 : 1 })}
    >
      <AppText variant="bodyStrong">
        {food.name}
        {food.brand ? ` · ${food.brand}` : ''}
      </AppText>
      <View style={{ flexDirection: 'row', gap: space.sm, alignItems: 'center', flexWrap: 'wrap' }}>
        <Pill label={food.state === 'as_sold' ? 'Packaged' : food.state} tone={food.state === 'raw' ? 'estimate' : 'neutral'} />
        <AppText variant="caption" tone="muted">
          {Math.round(food.energy_kcal_100g)} kcal · {Math.round(food.protein_g_100g)} g protein per 100 g
          {detail ? ` · ${detail}` : ''}
        </AppText>
      </View>
    </Pressable>
  );
}
