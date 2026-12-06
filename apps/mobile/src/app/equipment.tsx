import { router } from 'expo-router';
import { useEffect, useState } from 'react';
import { ActivityIndicator } from 'react-native';

import { forge, type EquipmentItem, type LimitationTag } from '@/api/forge';
import { describeError } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Checkbox, Notice } from '@/components/Form';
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

const toggle = <T,>(list: T[], item: T) =>
  list.includes(item) ? list.filter((x) => x !== item) : [...list, item];

export default function EquipmentScreen() {
  const { colors } = useTheme();
  const [items, setItems] = useState<EquipmentItem[] | null>(null);
  const [owned, setOwned] = useState<string[]>([]);
  const [limits, setLimits] = useState<LimitationTag[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    Promise.all([forge.equipment(), forge.myEquipment(), forge.limitations()])
      .then(([all, mine, current]) => {
        if (!active) return;
        setItems(all);
        setOwned(mine);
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
      await forge.saveEquipment(owned);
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
      intro="Tick what you can use. Bodyweight work needs nothing."
      // Saving before the lists have loaded would wipe them.
      primary={{ label: 'Save', onPress: () => void save(), busy, disabled: !items }}
      onBack={() => router.back()}
    >
      {error ? <Notice tone="danger">{error}</Notice> : null}
      {!items && !error ? <ActivityIndicator color={colors.textMuted} accessibilityLabel="Loading" /> : null}
      {items?.map((item) => (
        <Checkbox key={item.id} checked={owned.includes(item.id)} accessibilityLabel={item.name} onChange={() => setOwned((list) => toggle(list, item.id))}>
          <AppText>{item.name}</AppText>
        </Checkbox>
      ))}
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
