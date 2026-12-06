import { useEffect, useState } from 'react';
import { ActivityIndicator, View } from 'react-native';

import { forge, type ExerciseSummary } from '@/api/forge';
import { describeError } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button } from '@/components/Card';
import { Chips, Notice, TextField } from '@/components/Form';
import { NavRow } from '@/components/NavRow';
import { words } from '@/features/training';
import { useTheme } from '@/theme';

const REASONS = ['Equipment is taken', 'Pain or discomfort', 'Too hard today', 'Prefer something else'];

interface Props {
  /** Swapping needs a reason, kept with the session (rule 6); adding does not. */
  askReason: boolean;
  onPick: (exercise: ExerciseSummary, reason: string) => void;
  onClose: () => void;
}

/** Search the library. Needs a connection; the rest of the workout never does. */
export function Picker({ askReason, onPick, onClose }: Props) {
  const { colors, space } = useTheme();
  const [q, setQ] = useState('');
  const [items, setItems] = useState<ExerciseSummary[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [chosen, setChosen] = useState<ExerciseSummary | null>(null);
  const [reason, setReason] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    const timer = setTimeout(() => {
      forge
        .exercises({ q, available_only: true })
        .then((page) => live && (setItems(page.items), setError(null)))
        .catch((caught) => live && setError(`${describeError(caught)} Swapping and adding exercises need a connection.`));
    }, 250);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [q]);

  if (chosen) {
    return (
      <View style={{ gap: space.md }}>
        <AppText variant="heading">Swap to {chosen.name}?</AppText>
        <Chips label="Why" options={REASONS.map((r) => ({ value: r, label: r }))} value={reason} onChange={setReason} />
        <Button label="Swap" disabled={!reason} onPress={() => onPick(chosen, reason ?? '')} />
        <Button label="Back" variant="secondary" onPress={() => setChosen(null)} />
      </View>
    );
  }
  return (
    <View style={{ gap: space.md }}>
      <TextField label="Search the library" value={q} onChangeText={setQ} />
      {error ? <Notice tone="warning">{error}</Notice> : null}
      {!items && !error ? <ActivityIndicator color={colors.textMuted} accessibilityLabel="Loading" /> : null}
      {items?.slice(0, 12).map((item) => (
        <NavRow
          key={item.id}
          icon="barbell-outline"
          label={item.name}
          detail={item.primary_muscles.map(words).join(', ')}
          onPress={() => (askReason ? setChosen(item) : onPick(item, ''))}
        />
      ))}
      <Button label="Cancel" variant="secondary" onPress={onClose} />
    </View>
  );
}
