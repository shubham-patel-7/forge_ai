import { router } from 'expo-router';
import { useState } from 'react';
import { ActivityIndicator, Alert } from 'react-native';

import { forge, type ScreeningKind, type ScreeningResult } from '@/api/forge';
import { describeError } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button, Card, Pill } from '@/components/Card';
import { Notice } from '@/components/Form';
import { Screen } from '@/components/Screen';
import { useLoad } from '@/lib/useLoad';
import { useTheme } from '@/theme';

const CHECKS: { kind: ScreeningKind; title: string }[] = [
  { kind: 'parq', title: 'Health check' },
  { kind: 'scoff', title: 'Food and body image' },
  { kind: 'special_situation', title: 'Special situations' },
];

export default function Safety() {
  const { colors } = useTheme();
  const { data, error, loading, reload } = useLoad<ScreeningResult[]>(forge.screening);
  const [actionError, setActionError] = useState<string | null>(null);

  function confirmClearance() {
    Alert.alert(
      'Confirm medical clearance',
      'Only confirm this if a doctor has told you it is safe for you to exercise. FORGE will then offer full programmes.',
      [
        { text: 'Cancel', style: 'cancel' },
        {
          text: 'A doctor has cleared me',
          onPress: () => {
            void forge
              .confirmClearance()
              .then(reload)
              .catch((caught: unknown) => setActionError(describeError(caught)));
          },
        },
      ],
    );
  }

  return (
    <Screen eyebrow="Settings" title="Safety checks" onBack={() => router.back()}>
      <AppText tone="muted">
        These checks decide which features are safe to offer. FORGE keeps only the result of
        each check, never your answers, and does not diagnose anything.
      </AppText>
      {loading ? <ActivityIndicator color={colors.textMuted} accessibilityLabel="Loading" /> : null}
      {error ? <Notice tone="danger">{error}</Notice> : null}
      {actionError ? <Notice tone="danger">{actionError}</Notice> : null}
      {data
        ? CHECKS.map((check) => {
            const results = data.filter((result) => result.kind === check.kind);
            const limited = results.some((result) => result.restrictions.length > 0);
            const needsClearance = results.some((result) => result.restrictions.includes('low_intensity_only'));
            return (
              <Card key={check.kind}>
                <AppText variant="label" tone="faint">
                  {check.title}
                </AppText>
                {results.length === 0 ? (
                  <Pill label="Not taken" tone="neutral" />
                ) : (
                  <Pill label={limited ? 'Limits apply' : 'No limits'} tone={limited ? 'accent' : 'success'} />
                )}
                {results.map((result) => (
                  <AppText key={result.outcome} tone="muted">
                    {result.message}
                  </AppText>
                ))}
                {needsClearance ? <Button label="A doctor has cleared me" onPress={confirmClearance} /> : null}
                <Button
                  label={results.length === 0 ? 'Take this check' : 'Retake this check'}
                  variant="secondary"
                  onPress={() => router.push({ pathname: '/settings/retake', params: { kind: check.kind } })}
                />
              </Card>
            );
          })
        : null}
    </Screen>
  );
}
