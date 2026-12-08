import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { ActivityIndicator, View } from 'react-native';

import { forge } from '@/api/forge';
import { cachedToday, rememberToday, startToday, useWorkout } from '@/workout/runtime';
import { describeError } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button, Card, Pill } from '@/components/Card';
import { Notice } from '@/components/Form';
import { NavRow } from '@/components/NavRow';
import { Screen } from '@/components/Screen';
import { ReadinessCheck } from '@/features/readiness';
import { DaySlots, words } from '@/features/training';
import { useLoad } from '@/lib/useLoad';
import { useTheme } from '@/theme';

async function loadTrain() {
  const [today, programs, library] = await Promise.all([
    forge.today(),
    forge.programs(),
    forge.programLibrary(),
  ]);
  // Keep today's plan on the phone so the workout can start with no signal at the gym.
  await rememberToday(today);
  return { today, programs, library };
}

export default function TrainScreen() {
  const { colors } = useTheme();
  const { data, error, loading, refreshing, reload } = useLoad(loadTrain);
  const [busy, setBusy] = useState(false);
  const [startError, setStartError] = useState<string | null>(null);
  const [skippedCheck, setSkippedCheck] = useState(false);
  const { ready, session } = useWorkout();
  const unfinished = session && session.status !== 'completed' ? session : null;

  async function begin() {
    await startToday(planned);
    router.push('/workout');
  }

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
  // A workout left open on an earlier day: say so, so "Resume" is not mistaken for today's plan.
  const leftOpen = unfinished && today && unfinished.localDate !== today.local_date ? unfinished : null;
  const resumeLabel = leftOpen ? `Resume ${leftOpen.localDate} workout` : 'Resume workout';
  // A rest day has nothing planned, so a workout then is a free one (no programme day).
  const planned = today?.day && today.day.intensity_tag !== 'rest' && today.day.slots.length > 0 ? today.day : null;
  // Offline, or the server is down: the copy saved earlier today is still a real plan.
  const [cached, setCached] = useState<Awaited<ReturnType<typeof cachedToday>>>(null);
  useFocusEffect(
    useCallback(() => {
      if (ready) void cachedToday().then(setCached);
    }, [ready]),
  );
  return (
    <Screen
      eyebrow="Train"
      title="Training"
      refreshing={refreshing}
      onRefresh={() => void reload()}
    >
      {loading ? <ActivityIndicator color={colors.textMuted} accessibilityLabel="Loading" /> : null}
      {error ? <Notice tone="danger">{error}</Notice> : null}
      {error && !today && !unfinished && cached?.day ? (
        <Card>
          <AppText variant="label" tone="faint">
            Today · saved on this phone
          </AppText>
          <AppText variant="title">{cached.day.title}</AppText>
          <Button
            label="Start workout"
            onPress={() => void startToday(cached.day).then(() => router.push('/workout'))}
          />
        </Card>
      ) : null}
      {error && unfinished ? (
        <Button label="Resume workout" onPress={() => router.push('/workout')} />
      ) : null}
      {startError ? <Notice tone="warning">{startError}</Notice> : null}

      {today ? (
        <Card>
          <AppText variant="label" tone="faint">
            Today
          </AppText>
          {leftOpen ? (
            <Notice tone="warning">
              {`${leftOpen.title ?? 'A free workout'} from ${leftOpen.localDate} is still open. Finish it (or log what you did), then start today's.`}
            </Notice>
          ) : null}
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
              {planned && !unfinished && today.readiness === 'unknown' && !skippedCheck ? (
                <ReadinessCheck onSaved={() => void reload()} onSkip={() => setSkippedCheck(true)} />
              ) : null}
              {unfinished ? (
                <Button label={resumeLabel} onPress={() => router.push('/workout')} />
              ) : (
                <Button
                  label={planned ? 'Start workout' : 'Start a free workout'}
                  variant={planned ? 'primary' : 'secondary'}
                  disabled={!ready}
                  onPress={() => void begin()}
                />
              )}
            </>
          ) : (
            <>
              <AppText tone="muted">
                {today.kind === 'no_active_program'
                  ? 'No active programme. Build one or start the 4-week block below.'
                  : 'Rest day.'}
              </AppText>
              {unfinished ? (
                <Button label={resumeLabel} onPress={() => router.push('/workout')} />
              ) : (
                <Button
                  label="Start a free workout"
                  variant="secondary"
                  disabled={!ready}
                  onPress={() => void begin()}
                />
              )}
            </>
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
        <NavRow
          icon="sparkles-outline"
          label="Build a plan"
          onPress={() => router.push('/programs/generate')}
        />
        <NavRow
          icon="library-outline"
          label="Exercise library"
          onPress={() => router.push('/exercises')}
        />
        <NavRow
          icon="time-outline"
          label="Workout history"
          onPress={() => router.push('/history')}
        />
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
              onPress={() =>
                router.push({
                  pathname: '/programs/[id]',
                  params: { id: program.id },
                })
              }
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
          <Button
            label={busy ? 'Preparing…' : 'Start this block'}
            variant="secondary"
            disabled={busy}
            onPress={() => void start(block.id)}
          />
        </Card>
      ))}
    </Screen>
  );
}
