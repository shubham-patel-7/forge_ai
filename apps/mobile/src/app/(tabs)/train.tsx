import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { ActivityIndicator, View } from 'react-native';

import { forge } from '@/api/forge';
import { describeError } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button, Card, Pill } from '@/components/Card';
import { Notice } from '@/components/Form';
import { NavRow } from '@/components/NavRow';
import { Screen } from '@/components/Screen';
import { DaySlots, words } from '@/features/training';
import { useLoad } from '@/lib/useLoad';
import { useTheme } from '@/theme';

async function loadTrain() {
  const [today, programs, library] = await Promise.all([
    forge.today(),
    forge.programs(),
    forge.programLibrary(),
  ]);
  return { today, programs, library };
}

export default function TrainScreen() {
  const { colors } = useTheme();
  const { data, error, loading, refreshing, reload } = useLoad(loadTrain);
  const [busy, setBusy] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);

  useFocusEffect(
    useCallback(() => {
      void reload();
    }, [reload]),
  );

  async function start(id: string) {
    setBusy(true);
    setStartError(null);
    try {
      const program = await forge.startLibrary(id);
      router.push({ pathname: '/programs/[id]', params: { id: program.id } });
    } catch (caught) {
      setStartError(describeError(caught));
    } finally {
      setBusy(false);
    }
  }

  const today = data?.today;
  return (
    <Screen eyebrow="Train" title="Training" refreshing={refreshing} onRefresh={() => void reload()}>
      {loading ? <ActivityIndicator color={colors.textMuted} accessibilityLabel="Loading" /> : null}
      {error ? <Notice tone="danger">{error}</Notice> : null}
      {startError ? <Notice tone="warning">{startError}</Notice> : null}

      {today ? (
        <Card>
          <AppText variant="label" tone="faint">
            Today
          </AppText>
          {today.spacing_flags.map((flag) => (
            <Notice key={flag} tone="warning">
              {flag}
            </Notice>
          ))}
          {today.day ? (
            <>
              <AppText variant="title">{today.day.title}</AppText>
              <View style={{ flexDirection: 'row', gap: 8, flexWrap: 'wrap' }}>
                <Pill label={words(today.day.intensity_tag)} tone="accent" />
                <Pill label={`Week ${today.week_number} · ${today.phase_name}`} />
              </View>
              <DaySlots day={today.day} />
              <AppText variant="caption" tone="faint">
                Logging sets arrives in the next milestone.
              </AppText>
            </>
          ) : (
            <AppText tone="muted">
              {today.kind === 'no_active_program'
                ? 'No active programme. Build one or start the 4-week block below.'
                : 'Rest day.'}
            </AppText>
          )}
        </Card>
      ) : null}

      <Card>
        <AppText variant="label" tone="faint">
          Set up
        </AppText>
        <NavRow
          icon="construct-outline"
          label="Equipment and limitations"
          detail="Plans only use what you have"
          onPress={() => router.push('/equipment')}
        />
        <NavRow icon="sparkles-outline" label="Build a plan" onPress={() => router.push('/programs/generate')} />
        <NavRow icon="library-outline" label="Exercise library" onPress={() => router.push('/exercises')} />
      </Card>

      {data && data.programs.length > 0 ? (
        <Card>
          <AppText variant="label" tone="faint">
            My programmes
          </AppText>
          {data.programs.map((program) => (
            <NavRow
              key={program.id}
              icon={program.status === 'active' ? 'checkmark-circle' : 'document-text-outline'}
              label={program.name}
              detail={`${program.status === 'active' ? 'Active · ' : ''}${program.duration_weeks} weeks · ${program.days_per_week} days a week`}
              onPress={() => router.push({ pathname: '/programs/[id]', params: { id: program.id } })}
            />
          ))}
        </Card>
      ) : null}

      {data?.library.map((block) => (
        <Card key={block.id}>
          <AppText variant="label" tone="faint">
            Programme library
          </AppText>
          <AppText variant="heading">{block.name}</AppText>
          <AppText tone="muted">
            {block.duration_weeks} weeks, fitted to your equipment and limitations. Draft content,
            not expert reviewed.
          </AppText>
          <Button label={busy ? 'Preparing…' : 'Start this block'} variant="secondary" disabled={busy} onPress={() => void start(block.id)} />
        </Card>
      ))}
    </Screen>
  );
}
