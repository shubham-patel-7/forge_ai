import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { ActivityIndicator, Alert, Pressable, View } from 'react-native';

import { forge, type FoodLog } from '@/api/forge';
import { describeError } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button, Card } from '@/components/Card';
import { Chips, Notice } from '@/components/Form';
import { Screen } from '@/components/Screen';
import { useLoad } from '@/lib/useLoad';
import { groupBySlot, macroLine, slotForHour, slotLabel } from '@/nutrition/model';
import { MacroBars } from '@/nutrition/ui';
import { useWorkout } from '@/workout/runtime';
import { useTheme } from '@/theme';

export default function FoodLogScreen() {
  const { colors, space } = useTheme();
  const { pending, sync } = useWorkout();
  const { data, error, loading, refreshing, reload } = useLoad(async () => {
    const [day, macros] = await Promise.all([forge.foodDay(), forge.macros().catch(() => null)]);
    return { day, target: macros?.targets ?? day.targets };
  });
  const [problem, setProblem] = useState<string | null>(null);
  useFocusEffect(
    useCallback(() => {
      void reload();
    }, [reload]),
  );
  // Queued entries reach the server in the background; reload when the queue empties.
  const [seen, setSeen] = useState(pending);
  if (seen !== pending) {
    setSeen(pending);
    if (pending === 0) void reload();
  }

  function remove(entry: FoodLog) {
    Alert.alert(`Remove ${entry.name}?`, undefined, [
      { text: 'Cancel', style: 'cancel' },
      {
        text: 'Remove',
        style: 'destructive',
        onPress: () => void forge.deleteFoodLog(entry.id).then(reload, (e) => setProblem(describeError(e))),
      },
    ]);
  }

  async function saveMeal(slot: string, entries: FoodLog[]) {
    const items = entries.flatMap((e) => (e.food_item_id ? [{ food_item_id: e.food_item_id, quantity_g: e.quantity_g }] : []));
    if (items.length === 0) return setProblem('Only foods from the database can be saved as a meal.');
    try {
      await forge.saveMeal({ name: `${slotLabel(slot)} (${items.length} foods)`, items });
      setProblem(null);
      Alert.alert('Saved', 'Find it under Saved meals when you add food.');
    } catch (caught) {
      setProblem(describeError(caught));
    }
  }

  async function setComplete(on: boolean) {
    try {
      await forge.setDayComplete(on);
      await reload();
    } catch (caught) {
      setProblem(describeError(caught));
    }
  }

  const day = data?.day;
  return (
    <Screen
      eyebrow="Today"
      title="Food log"
      onBack={() => router.back()}
      refreshing={refreshing}
      onRefresh={() => void reload()}
      action={{
        icon: 'add',
        label: 'Add food',
        onPress: () => router.push({ pathname: '/nutrition/add', params: { slot: slotForHour(new Date().getHours()) } }),
      }}
    >
      {loading ? <ActivityIndicator color={colors.textMuted} accessibilityLabel="Loading" /> : null}
      {error ? <Notice tone="danger">{error}</Notice> : null}
      {problem ? <Notice tone="danger">{problem}</Notice> : null}
      {pending > 0 ? (
        <Notice tone={sync === 'offline' ? 'warning' : 'info'}>
          {sync === 'offline'
            ? `${pending} change(s) saved on this phone. They send when you are back online.`
            : `Sending ${pending} change(s)…`}
        </Notice>
      ) : null}

      {day && data?.target ? (
        <Card>
          <MacroBars eaten={day.totals} target={data.target} />
        </Card>
      ) : null}

      {day && day.entries.length === 0 ? (
        <Card>
          <AppText tone="muted">Nothing logged today. Weigh food in grams when you can; household measures are estimates.</AppText>
          <Button label="Add food" onPress={() => router.push({ pathname: '/nutrition/add', params: { slot: slotForHour(new Date().getHours()) } })} />
        </Card>
      ) : null}

      {day
        ? groupBySlot(day.entries).map(({ slot, entries }) => (
            <Card key={slot}>
              <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
                <AppText variant="label" tone="faint">
                  {slotLabel(slot)}
                </AppText>
                <Pressable accessibilityRole="button" onPress={() => void saveMeal(slot, entries)} hitSlop={15}>
                  <AppText variant="caption" tone="accent">
                    Save as meal
                  </AppText>
                </Pressable>
              </View>
              {entries.map((e) => (
                <Pressable
                  key={e.id}
                  accessibilityRole="button"
                  accessibilityHint="Opens options to remove"
                  onPress={() => remove(e)}
                  style={{ gap: space.xs, paddingVertical: space.xs }}
                >
                  <AppText variant="bodyStrong">{e.name}</AppText>
                  <AppText variant="caption" tone="muted">
                    {e.serving_label && e.serving_count ? `${e.serving_count} ${e.serving_label} · ` : ''}
                    {Math.round(e.quantity_g)} g · {macroLine(e.nutrients)}
                  </AppText>
                </Pressable>
              ))}
              <Button
                label={`Add to ${slotLabel(slot).toLowerCase()}`}
                variant="secondary"
                onPress={() => router.push({ pathname: '/nutrition/add', params: { slot } })}
              />
            </Card>
          ))
        : null}

      {day ? (
        <Card>
          <Chips
            label="Is today fully logged?"
            options={[
              { value: 'yes', label: 'Yes, everything' },
              { value: 'no', label: 'Not yet' },
            ]}
            value={day.complete_logged_day ? 'yes' : 'no'}
            onChange={(v) => v && void setComplete(v === 'yes')}
          />
          <AppText variant="caption" tone="faint">
            Only fully logged days count toward your maintenance estimate.
          </AppText>
        </Card>
      ) : null}
    </Screen>
  );
}
