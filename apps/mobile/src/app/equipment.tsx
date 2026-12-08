import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { ActivityIndicator, View } from 'react-native';

import { forge, type EquipmentItem, type EquipmentState, type LimitationTag } from '@/api/forge';
import { describeError } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Checkbox, Chips, Notice } from '@/components/Form';
import { StepScreen } from '@/components/StepScreen';
import { words } from '@/features/training';
import { useTheme } from '@/theme';

const LIMITATIONS: LimitationTag[] = [
  'shoulder',
  'knee',
  'low_back',
  'wrist',
  'elbow',
  'ankle',
  'achilles',
  'hamstring',
  'high_impact',
];

// "unavailable" exists in the API but is the same as not ticking the item, so it is not offered.
const STATES: { value: EquipmentState; label: string }[] = [
  { value: 'available', label: 'Yes' },
  { value: 'limited', label: 'Light only' },
  { value: 'busy', label: 'Often taken' },
  { value: 'occasional', label: 'Some days' },
];
const HINT: Partial<Record<EquipmentState, string>> = {
  limited: 'Swaps that need heavier loads rank lower.',
  busy: 'Plans still use it; a swap is one tap away in the workout.',
  occasional: 'Plans will not rely on it. You can still swap to it on the day.',
};

const toggle = <T,>(list: T[], item: T) =>
  list.includes(item) ? list.filter((x) => x !== item) : [...list, item];

export default function EquipmentScreen() {
  const { colors, space } = useTheme();
  const [items, setItems] = useState<EquipmentItem[] | null>(null);
  const [owned, setOwned] = useState<Record<string, EquipmentState>>({});
  const [limits, setLimits] = useState<LimitationTag[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    Promise.all([forge.equipment(), forge.myEquipment(), forge.limitations()])
      .then(([all, mine, current]) => {
        if (!active) return;
        setItems(all);
        setOwned(Object.fromEntries(mine.filter((m) => m.state !== 'unavailable').map((m) => [m.equipment_id, m.state])));
        setLimits(current);
      })
      .catch((caught: unknown) => active && setError(describeError(caught)));
    return () => {
      active = false;
    };
  }, []);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await forge.saveEquipment(Object.entries(owned).map(([equipment_id, state]) => ({ equipment_id, state })));
      await forge.saveLimitations(limits);
      router.back();
    } catch (caught) {
      setError(describeError(caught));
      setBusy(false);
    }
  }

  return (
    <StepScreen
      title="Equipment and limitations"
      intro="Tick what you can use, and say how usable it is. Bodyweight work needs nothing."
      // Saving before the lists have loaded would wipe them.
      primary={{ label: 'Save', onPress: () => void save(), busy, disabled: !items }}
      onBack={() => router.back()}
    >
      {error ? <Notice tone="danger">{error}</Notice> : null}
      {!items && !error ? <ActivityIndicator color={colors.textMuted} accessibilityLabel="Loading" /> : null}
      {items?.map((item) => {
        const state = owned[item.id];
        return (
          <View key={item.id} style={{ gap: space.sm }}>
            <Checkbox
              checked={state !== undefined}
              accessibilityLabel={item.name}
              onChange={() =>
                setOwned(({ [item.id]: had, ...rest }) => (had ? rest : { ...rest, [item.id]: 'available' }))
              }
            >
              <AppText>{item.name}</AppText>
            </Checkbox>
            {state ? (
              <View style={{ paddingLeft: space.xl, gap: space.xs }}>
                <Chips
                  label="How usable?"
                  options={STATES}
                  value={state}
                  onChange={(next) => setOwned((all) => ({ ...all, [item.id]: next ?? 'available' }))}
                />
                {HINT[state] ? (
                  <AppText variant="caption" tone="faint">
                    {HINT[state]}
                  </AppText>
                ) : null}
              </View>
            ) : null}
          </View>
        );
      })}
      {items ? (
        <>
          <AppText variant="heading">Anything to work around?</AppText>
          <AppText tone="muted">
            Exercises that may not suit these are left out. This is not a diagnosis; see a clinician
            about pain that persists.
          </AppText>
          {LIMITATIONS.map((tag) => {
            const label = tag === 'high_impact' ? 'Avoid high-impact work' : words(tag);
            return (
              <Checkbox key={tag} checked={limits.includes(tag)} accessibilityLabel={label} onChange={() => setLimits((list) => toggle(list, tag))}>
                <AppText>{label}</AppText>
              </Checkbox>
            );
          })}
        </>
      ) : null}
    </StepScreen>
  );
}
