import { router, useFocusEffect } from 'expo-router';
import { useCallback, useEffect, useRef, useState } from 'react';
import { ActivityIndicator } from 'react-native';

import { forge, type ExerciseSummary } from '@/api/forge';
import { describeError } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button, Card } from '@/components/Card';
import { Checkbox, Chips, Notice, TextField } from '@/components/Form';
import { NavRow } from '@/components/NavRow';
import { Screen } from '@/components/Screen';
import { words } from '@/features/training';
import { useTheme } from '@/theme';

const MUSCLES = ['chest', 'lats', 'upper_back', 'front_delts', 'biceps', 'triceps', 'quads', 'glutes', 'hamstrings', 'calves', 'abs'];

export default function ExerciseLibrary() {
  const { colors } = useTheme();
  const [q, setQ] = useState('');
  const [muscle, setMuscle] = useState<string | null>(null);
  const [mine, setMine] = useState(false);
  const [favourites, setFavourites] = useState(false);
  const [items, setItems] = useState<ExerciseSummary[] | null>(null);
  const [cursor, setCursor] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const latest = useRef(0);

  const load = useCallback(
    async (after?: string) => {
      const request = ++latest.current; // a slow, older search must not overwrite a newer one
      try {
        const page = await forge.exercises({
          q,
          muscle: muscle ?? undefined,
          available_only: mine,
          favourites_only: favourites,
          cursor: after,
        });
        if (request !== latest.current) return;
        setItems((previous) => (after && previous ? [...previous, ...page.items] : page.items));
        setCursor(page.next_cursor ?? null);
        setError(null);
      } catch (caught) {
        if (request === latest.current) setError(describeError(caught));
      }
    },
    [q, muscle, mine, favourites],
  );

  useEffect(() => {
    const timer = setTimeout(() => void load(), 250);
    return () => clearTimeout(timer);
  }, [load]);
  useFocusEffect(
    useCallback(() => {
      void load();
    }, [load]),
  );

  return (
    <Screen
      eyebrow="Train"
      title="Exercises"
      onBack={() => router.back()}
      action={{ icon: 'add', label: 'Add your own exercise', onPress: () => router.push('/exercises/new') }}
    >
      <TextField label="Search" value={q} onChangeText={setQ} autoCorrect={false} />
      <Chips label="Muscle" optional options={MUSCLES.map((m) => ({ value: m, label: words(m) }))} value={muscle} onChange={setMuscle} />
      <Checkbox checked={mine} onChange={setMine} accessibilityLabel="Only what my equipment allows">
        <AppText>Only what my equipment allows</AppText>
      </Checkbox>
      <Checkbox checked={favourites} onChange={setFavourites} accessibilityLabel="Favourites only">
        <AppText>Favourites only</AppText>
      </Checkbox>
      {error ? <Notice tone="danger">{error}</Notice> : null}
      {!items && !error ? <ActivityIndicator color={colors.textMuted} accessibilityLabel="Loading" /> : null}
      {items ? (
        <Card>
          {items.length === 0 ? <AppText tone="muted">Nothing matches those filters.</AppText> : null}
          {items.map((item) => (
            <NavRow
              key={item.id}
              icon={item.is_favourite ? 'star' : 'barbell-outline'}
              label={item.name}
              detail={[item.primary_muscles.map(words).join(', '), item.is_custom ? 'Your own' : item.review_status === 'draft' ? 'Draft' : '']
                .filter(Boolean)
                .join(' · ')}
              onPress={() => router.push({ pathname: '/exercises/[id]', params: { id: item.id } })}
            />
          ))}
        </Card>
      ) : null}
      {cursor ? <Button label="Show more" variant="secondary" onPress={() => void load(cursor)} /> : null}
    </Screen>
  );
}
