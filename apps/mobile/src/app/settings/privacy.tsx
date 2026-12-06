import { router } from 'expo-router';
import { useState } from 'react';
import { ActivityIndicator, Alert, Linking, View } from 'react-native';

import { api, forge, type Consent, type ExportJob } from '@/api/forge';
import { describeError, useSession } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button, Card, Row } from '@/components/Card';
import { Checkbox, Notice } from '@/components/Form';
import { Screen } from '@/components/Screen';
import { useLoad } from '@/lib/useLoad';
import { useTheme } from '@/theme';

const PURPOSE: Record<Consent['purpose'], string> = {
  terms: 'Terms of use',
  health_data: 'Use of health data',
  ai_coach: 'AI coach',
  analytics: 'Usage analytics',
  marketing: 'Product news by email',
};
const OPTIONAL: Consent['purpose'][] = ['marketing'];

export default function Privacy() {
  const { colors, space } = useTheme();
  const { reload } = useSession();
  const consents = useLoad<Consent[]>(forge.consents);
  const [job, setJob] = useState<ExportJob | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const granted = (purpose: Consent['purpose']) =>
    consents.data?.find((consent) => consent.purpose === purpose)?.granted ?? false;

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError(null);
    try {
      await action();
    } catch (caught) {
      setError(describeError(caught));
    } finally {
      setBusy(false);
    }
  }

  const startExport = () => run(async () => setJob(await forge.startExport()));
  const checkExport = () =>
    run(async () => {
      if (job) setJob(await forge.exportStatus(job.job_id));
    });

  function confirmDelete() {
    Alert.alert(
      'Delete your account?',
      'You will be signed out now and will not be able to sign back in. Your data is permanently erased after 30 days.',
      [
        { text: 'Cancel', style: 'cancel' },
        {
          text: 'Delete account',
          style: 'destructive',
          onPress: () =>
            void run(async () => {
              await forge.deleteAccount();
              await api.clearTokens();
              await reload();
            }),
        },
      ],
    );
  }

  return (
    <Screen eyebrow="Settings" title="Privacy" onBack={() => router.back()}>
      {error ? <Notice tone="danger">{error}</Notice> : null}

      <Card>
        <AppText variant="label" tone="faint">
          What you have agreed to
        </AppText>
        {consents.loading ? <ActivityIndicator color={colors.textMuted} accessibilityLabel="Loading" /> : null}
        {consents.error ? <Notice tone="danger">{consents.error}</Notice> : null}
        <View style={{ gap: space.sm }}>
          {consents.data
            ?.filter((consent) => !OPTIONAL.includes(consent.purpose))
            .map((consent) => (
              <Row
                key={consent.purpose}
                label={PURPOSE[consent.purpose]}
                value={`${consent.granted ? 'Agreed' : 'Withdrawn'} · ${consent.document_version}`}
              />
            ))}
        </View>
        {consents.data
          ? OPTIONAL.map((purpose) => (
              <Checkbox
                key={purpose}
                checked={granted(purpose)}
                accessibilityLabel={PURPOSE[purpose]}
                onChange={(next) =>
                  void run(async () => {
                    await forge.recordConsent(purpose, next);
                    await consents.reload();
                  })
                }
              >
                <AppText>{PURPOSE[purpose]}</AppText>
                <AppText variant="caption" tone="muted">
                  Optional. Change it whenever you like.
                </AppText>
              </Checkbox>
            ))
          : null}
        <AppText variant="caption" tone="faint">
          FORGE cannot work without the first two. To withdraw them, delete your account below.
          The terms are still a draft and have not had legal review.
        </AppText>
      </Card>

      <Card>
        <AppText variant="label" tone="faint">
          Your data
        </AppText>
        <AppText tone="muted">
          Get a copy of everything FORGE holds about you as one file. Passwords and sign-in
          tokens are never included.
        </AppText>
        {job ? (
          <Row
            label="Export"
            value={{ queued: 'Waiting', running: 'Preparing', done: 'Ready', failed: 'Failed' }[job.status]}
          />
        ) : null}
        {job?.status === 'done' && job.download_url ? (
          <>
            <Button label="Open download link" onPress={() => void Linking.openURL(job.download_url ?? '')} />
            <AppText variant="caption" tone="faint">
              The link works for 15 minutes. Ask for a new export if it has expired.
            </AppText>
          </>
        ) : null}
        {job && (job.status === 'queued' || job.status === 'running') ? (
          <Button label="Check again" variant="secondary" disabled={busy} onPress={() => void checkExport()} />
        ) : (
          <Button
            label={job ? 'Export again' : 'Export my data'}
            variant="secondary"
            disabled={busy}
            onPress={() => void startExport()}
          />
        )}
      </Card>

      <Card>
        <AppText variant="label" tone="danger">
          Delete account
        </AppText>
        <AppText tone="muted">
          Signs you out everywhere at once. Your data is permanently erased 30 days later and
          cannot be recovered after that.
        </AppText>
        <Button label="Delete my account" variant="secondary" disabled={busy} onPress={confirmDelete} />
      </Card>
    </Screen>
  );
}
