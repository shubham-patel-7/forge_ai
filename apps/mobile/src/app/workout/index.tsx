import Ionicons from '@expo/vector-icons/Ionicons';
import { router } from 'expo-router';
import { useKeepAwake } from 'expo-keep-awake';
import { useEffect, useState } from 'react';
import { ActivityIndicator, Alert, View } from 'react-native';

import { forge, type PersonalRecord } from '@/api/forge';
import { useSession } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button, Card, Pill, Row } from '@/components/Card';
import { Notice } from '@/components/Form';
import { Screen } from '@/components/Screen';
import { useTheme } from '@/theme';
import { formatClock, formatSpan } from '@/workout/format';
import { activeSeconds, exerciseDone, progressPct, totals, type LocalSession } from '@/workout/model';
import * as run from '@/workout/runtime';
import { Picker } from '@/workout/ui/Picker';
import { ExerciseCard } from '@/workout/ui/ExerciseCard';
import { formatMass } from '@/lib/units';
import { RecordRow } from '@/features/progress';

function useNow(active: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [active]);
  return now;
}

function SyncLine() {
  const { colors } = useTheme();
  const { sync, pending } = run.useWorkout();
  const text = {
    synced: 'Saved and synced',
    pending: `Saved on this phone · sending ${pending} change${pending === 1 ? '' : 's'}`,
    offline: `Saved on this phone · waiting for signal (${pending} to send)`,
  }[sync];
  const icon = sync === 'synced' ? 'cloud-done-outline' : sync === 'pending' ? 'cloud-upload-outline' : 'cloud-offline-outline';
  return (
    <View accessible accessibilityLabel={text} style={{ flexDirection: 'row', alignItems: 'center', gap: 6 }}>
      <Ionicons name={icon} size={16} color={sync === 'synced' ? colors.success : colors.textMuted} />
      <AppText variant="caption" tone="muted">
        {text}
      </AppText>
    </View>
  );
}

function RestBanner({ session, now }: { session: LocalSession; now: number }) {
  const rest = session.rest;
  if (!rest) return null;
  const left = Math.max(0, Math.round((rest.endsAt - now) / 1000));
  return (
    <Card>
      <AppText variant="label" tone="accent">
        {left > 0 ? 'Rest' : 'Rest is over'}
      </AppText>
      <AppText variant="numeral" accessibilityLiveRegion={left === 0 ? 'polite' : 'none'}>
        {left > 0 ? formatClock(left) : 'Ready'}
      </AppText>
      <Button label={left > 0 ? 'Skip rest' : 'Dismiss'} variant="secondary" onPress={() => void run.cancelRest()} />
    </Card>
  );
}

const HELP =
  'If you have chest pain, severe dizziness, fainting or unusual breathlessness, stop now and sit down. Get medical help, and call your local emergency number if it is severe or does not ease. FORGE cannot tell you what is wrong. If a joint or muscle hurts (not just effort or soreness), mark the exercise “This hurt”; it will not be progressed.';

export default function WorkoutScreen() {
  const { colors, space } = useTheme();
  const { phase, preferences, reload } = useSession();
  const { ready, session, rejections } = run.useWorkout();
  const [open, setOpen] = useState<string | null>(null);
  const [help, setHelp] = useState(false);
  const [adding, setAdding] = useState(false);
  const running = session?.status === 'active';
  const now = useNow(!!session && session.status !== 'completed');
  const system = preferences?.unit_system ?? 'metric';
  useKeepAwake();

  const firstOpen = session?.exercises.find((e) => !exerciseDone(e))?.id ?? null;
  const current = open ?? firstOpen;
  const leave = () => (phase === 'offline' ? void reload() : router.canGoBack() ? router.back() : router.replace('/'));

  if (!ready) return <ActivityIndicator style={{ flex: 1 }} color={colors.textMuted} accessibilityLabel="Loading" />;
  if (!session) {
    return (
      <Screen title="Workout" onBack={leave}>
        <AppText tone="muted">No workout in progress.</AppText>
      </Screen>
    );
  }

  if (session.status === 'completed') return <Summary session={session} system={system} onDone={leave} />;

  function finish() {
    const open = (session as LocalSession).exercises.flatMap((e) => (e.skipped ? [] : e.sets)).filter((s) => s.status === 'pending').length;
    const go = () => void run.finishWorkout();
    if (open === 0) return go();
    Alert.alert(`${open} set${open === 1 ? ' is' : 's are'} not logged`, 'Finish anyway? Unlogged sets stay as they are and do not count.', [
      { text: 'Keep going', style: 'cancel' },
      { text: 'Finish', onPress: go },
    ]);
  }

  return (
    <Screen eyebrow={session.intensity ? `Workout · ${session.intensity}` : 'Workout'} title={session.title ?? 'Workout'} onBack={phase === 'offline' ? undefined : leave}>
      <Card>
        <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-end' }}>
          <View>
            <AppText variant="label" tone="faint">
              {running ? 'Elapsed' : 'Paused'}
            </AppText>
            <AppText variant="numeral">{formatClock(activeSeconds(session, now))}</AppText>
          </View>
          <View style={{ alignItems: 'flex-end' }}>
            <AppText variant="label" tone="faint">
              Progress
            </AppText>
            <AppText variant="numeral">{Math.round(progressPct(session))}%</AppText>
          </View>
        </View>
        <SyncLine />
        <View style={{ flexDirection: 'row', gap: space.md }}>
          <View style={{ flex: 1 }}>
            <Button label={running ? 'Pause' : 'Resume'} variant="secondary" onPress={() => void (running ? run.pauseWorkout() : run.resumeWorkout())} />
          </View>
          <View style={{ flex: 1 }}>
            <Button label="Something feels wrong" variant="secondary" onPress={() => setHelp((v) => !v)} />
          </View>
        </View>
      </Card>

      {help ? (
        <Notice tone="danger" title="Stop and get help">
          {HELP}
        </Notice>
      ) : null}
      {rejections.length > 0 ? (
        <Notice tone="warning" title={`${rejections.length} change${rejections.length === 1 ? ' was' : 's were'} not accepted`}>
          <View style={{ gap: space.xs }}>
            {rejections.slice(0, 5).map((r, i) => (
              <AppText key={i} tone="muted">
                {r.what}: {r.reason}
              </AppText>
            ))}
            <Button label="Got it" variant="secondary" onPress={() => void run.dismissRejections()} />
          </View>
        </Notice>
      ) : null}
      {!running ? <Notice>Workout paused. Resume to keep logging; the clock is stopped.</Notice> : null}

      <RestBanner session={session} now={now} />

      {session.exercises.length === 0 ? (
        <AppText tone="muted">A free session: add the first exercise below.</AppText>
      ) : null}
      {session.exercises.map((e, i) => (
        <ExerciseCard
          key={e.id}
          sessionId={session.id}
          exercise={e}
          open={current === e.id}
          first={i === 0}
          last={i === session.exercises.length - 1}
          system={system}
          disabled={!running}
          onToggle={() => setOpen(current === e.id ? '' : e.id)}
        />
      ))}

      {adding ? (
        <Card>
          <Picker
            askReason={false}
            onClose={() => setAdding(false)}
            onPick={(exercise) => {
              setAdding(false);
              void run.addExercise(exercise);
            }}
          />
        </Card>
      ) : (
        <Button label="Add an exercise" variant="secondary" disabled={!running} onPress={() => setAdding(true)} />
      )}
      <Button label="Finish workout" onPress={finish} />
      <AppText variant="caption" tone="faint" style={{ textAlign: 'center' }}>
        Everything you log is saved on this phone first, so a lost signal or a closed app loses nothing.
      </AppText>
    </Screen>
  );
}

function Summary({ session, system, onDone }: { session: LocalSession; system: 'metric' | 'imperial'; onDone: () => void }) {
  const { workingSets, volumeKg } = totals(session);
  const { sync, pending } = run.useWorkout();
  const skipped = session.exercises.filter((e) => e.skipped).length;
  const [records, setRecords] = useState<PersonalRecord[]>([]);
  useEffect(() => {
    // Records are found by the server when the finished workout arrives there.
    if (sync === 'synced') void forge.records({ workout_session_id: session.id }).then(setRecords, () => {});
  }, [sync, session.id]);
  return (
    <Screen eyebrow="Workout complete" title={session.title ?? 'Workout'}>
      <Card>
        <Row label="Time" value={formatSpan(activeSeconds(session, 0))} />
        <Row label="Working sets" value={String(workingSets)} />
        <Row label="Volume" value={volumeKg == null ? 'Not applicable' : formatMass(volumeKg, system)} />
        {skipped > 0 ? <Row label="Exercises skipped" value={String(skipped)} /> : null}
        <AppText variant="caption" tone="faint">
          Warm-up sets are not counted. Volume is weight × reps for completed working sets.
        </AppText>
      </Card>
      {records.length > 0 ? (
        <Card>
          <AppText variant="label" tone="faint">
            New personal records
          </AppText>
          {records.map((r) => (
            <RecordRow key={`${r.set_log_id}-${r.record_type}`} record={r} system={system} showName />
          ))}
        </Card>
      ) : null}
      {sync === 'synced' ? (
        <Pill label="Saved and synced" tone="success" />
      ) : (
        <Notice tone="info">{`Saved on this phone. ${pending} change${pending === 1 ? '' : 's'} will send when there is a signal.`}</Notice>
      )}
      <Button label="Done" onPress={onDone} />
    </Screen>
  );
}
