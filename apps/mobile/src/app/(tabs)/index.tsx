import { router, useFocusEffect } from 'expo-router';
import { useCallback, useState } from 'react';
import { ActivityIndicator, View } from 'react-native';

import { forge, type Assessment, type Insight, type ScreeningResult, type TodayWorkout } from '@/api/forge';
import { useSession } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button, Card, Pill, Row } from '@/components/Card';
import { Notice } from '@/components/Form';
import { Screen } from '@/components/Screen';
import { ReadinessCheck } from '@/features/readiness';
import { useLoad } from '@/lib/useLoad';
import { LABELS } from '@/onboarding/fields';
import { useTheme } from '@/theme';

interface HomeData {
  assessment: Assessment;
  screening: ScreeningResult[];
  today: TodayWorkout;
  /** Null when the coach is off or unreachable: Home never depends on it (rule 2). */
  plan: Insight[] | null;
}

async function loadHome(): Promise<HomeData> {
  const [assessment, screening, today, plan] = await Promise.all([
    forge.assessment(),
    forge.screening(),
    forge.today(),
    forge.coachPlan().catch(() => null),
  ]);
  return { assessment, screening, today, plan };
}

export default function HomeScreen() {
  const { colors, space } = useTheme();
  const { profile } = useSession();
  const { data, error, loading, refreshing, reload } = useLoad(loadHome);
  const [skippedCheck, setSkippedCheck] = useState(false);

  // Numbers may have changed on another screen (a weigh-in, a profile edit).
  useFocusEffect(
    useCallback(() => {
      void reload();
    }, [reload]),
  );

  const limited = data?.screening.filter((result) => result.restrictions.length > 0) ?? [];
  const tdee = data?.assessment.tdee_kcal;
  const bmr = data?.assessment.bmr_kcal;
  const bmi = data?.assessment.bmi;

  return (
    <Screen
      eyebrow="Home"
      title="FORGE"
      refreshing={refreshing}
      onRefresh={() => void reload()}
      action={{ icon: 'settings-outline', label: 'Settings', onPress: () => router.push('/settings') }}
    >
      {loading ? <ActivityIndicator color={colors.textMuted} accessibilityLabel="Loading" /> : null}
      {error ? (
        <Notice tone="danger" title="Could not load your data">
          {error}
        </Notice>
      ) : null}

      {limited.length > 0 ? (
        <Notice tone="warning" title="Some features are limited for your safety">
          <AppText tone="muted">
            {limited.some((result) => result.restrictions.includes('low_intensity_only'))
              ? 'Only low-intensity sessions will be offered until you confirm a doctor has cleared you. '
              : ''}
            See Settings, Safety checks for what applies and why.
          </AppText>
        </Notice>
      ) : null}

      {data?.today.readiness === 'unknown' && !skippedCheck ? (
        <Card>
          <ReadinessCheck onSaved={() => void reload()} onSkip={() => setSkippedCheck(true)} />
        </Card>
      ) : null}

      {data ? (
        <Card>
          <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
            <AppText variant="label" tone="faint">
              Your starting numbers
            </AppText>
            <Pill label="Estimate" tone="estimate" />
          </View>
          {tdee ? (
            <View
              accessible
              accessibilityLabel={`Estimated daily energy use: ${Math.round(tdee.value)} kilocalories a day`}
              style={{ flexDirection: 'row', alignItems: 'baseline', gap: space.sm }}
            >
              <AppText variant="numeral" tone="estimate">
                {Math.round(tdee.value).toLocaleString()}
              </AppText>
              <AppText tone="muted">kcal a day</AppText>
            </View>
          ) : (
            <AppText tone="muted">
              Your daily energy estimate will appear here once your profile has what it needs.
            </AppText>
          )}
          <View style={{ gap: space.sm }}>
            {bmr ? <Row label="At rest (BMR)" value={`${Math.round(bmr.value).toLocaleString()} kcal`} /> : null}
            {bmi ? <Row label="BMI" value={bmi.value.toFixed(1)} /> : null}
            {profile ? <Row label="Goal" value={LABELS.goal[profile.primary_goal]} /> : null}
          </View>
          <AppText variant="caption" tone="muted">
            A starting point from a formula. Once you have logged food and weight for a few weeks,
            the Nutrition tab can suggest a figure based on your own logs.
          </AppText>
          <Button label="See full assessment" variant="secondary" onPress={() => router.push('/assessment')} />
        </Card>
      ) : null}

      {data ? (
        <Card>
          <AppText variant="label" tone="faint">
            Today
          </AppText>
          <AppText variant="heading">
            {data.today.day?.title ??
              (data.today.kind === 'no_active_program' ? 'No training plan yet' : 'Rest day')}
          </AppText>
          {data.today.spacing_flags.map((flag) => (
            <AppText key={flag} tone="warning">
              {flag}
            </AppText>
          ))}
          <Button label="Open training" variant="secondary" onPress={() => router.push('/train')} />
        </Card>
      ) : null}

      {data?.plan?.length ? (
        <Card>
          <AppText variant="label" tone="faint">
            Coach
          </AppText>
          {data.plan.slice(0, 4).map((item) => (
            <View key={item.reason_code} style={{ gap: space.xs }}>
              <AppText variant="bodyStrong" tone={item.severity === 'safety' ? 'danger' : 'default'}>
                {item.title}
              </AppText>
              <AppText tone="muted">{item.body}</AppText>
            </View>
          ))}
          <Button label="Open coach" variant="secondary" onPress={() => router.push('/coach')} />
        </Card>
      ) : null}

      <AppText variant="caption" tone="faint" style={{ textAlign: 'center' }}>
        FORGE gives general fitness guidance. It is not medical advice.
      </AppText>
    </Screen>
  );
}
