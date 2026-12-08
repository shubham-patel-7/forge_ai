import { router } from 'expo-router';
import { useState } from 'react';
import { View } from 'react-native';

import { forge, type Preferences } from '@/api/forge';
import { API_URL, useHealth } from '@/api/health';
import { describeError, useSession, useSignOut } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button, Card, Pill, Row } from '@/components/Card';
import { Chips, Notice } from '@/components/Form';
import { NavRow } from '@/components/NavRow';
import { Screen } from '@/components/Screen';
import { useLoad } from '@/lib/useLoad';
import { useTheme } from '@/theme';

export default function Settings() {
  const { space } = useTheme();
  const { preferences, setPreferences } = useSession();
  const signOut = useSignOut();
  const account = useLoad(forge.me);
  const { state } = useHealth();
  const [error, setError] = useState<string | null>(null);

  async function change(patch: Partial<Preferences>) {
    if (!preferences) return;
    const previous = preferences;
    setPreferences({ ...preferences, ...patch }); // show the choice at once, undo if it fails
    setError(null);
    try {
      setPreferences(await forge.savePreferences({ ...preferences, ...patch }));
    } catch (caught) {
      setPreferences(previous);
      setError(describeError(caught));
    }
  }

  return (
    <Screen eyebrow="Settings" title="You" onBack={() => router.back()}>
      <Card>
        <AppText variant="label" tone="faint">
          Account
        </AppText>
        <AppText variant="bodyStrong">{account.data?.email ?? (account.error ? 'Could not load' : '…')}</AppText>
        <NavRow icon="person-outline" label="Profile" detail="Height, training, goal" onPress={() => router.push('/settings/profile')} />
        <NavRow icon="shield-checkmark-outline" label="Safety checks" detail="What applies to you, and retaking a check" onPress={() => router.push('/settings/safety')} />
        <NavRow icon="lock-closed-outline" label="Privacy and data" detail="Consents, export, delete account" onPress={() => router.push('/settings/privacy')} />
      </Card>

      {preferences ? (
        <Card>
          <AppText variant="label" tone="faint">
            Units and display
          </AppText>
          {error ? <Notice tone="danger">{error}</Notice> : null}
          <Chips
            label="Units"
            options={[
              { value: 'metric', label: 'kg, cm' },
              { value: 'imperial', label: 'lb, ft' },
            ]}
            value={preferences.unit_system}
            onChange={(value) => value && void change({ unit_system: value })}
          />
          <Chips
            label="BMI ranges"
            options={[
              { value: 'who', label: 'WHO' },
              { value: 'asian', label: 'WHO Asian' },
              { value: 'india', label: 'India' },
            ]}
            value={preferences.bmi_cutoff_set}
            onChange={(value) => value && void change({ bmi_cutoff_set: value })}
          />
          <Chips
            label="Resting energy equation"
            options={[
              { value: 'mifflin_st_jeor', label: 'Mifflin-St Jeor' },
              { value: 'katch_mcardle', label: 'Katch-McArdle' },
            ]}
            value={preferences.bmr_equation}
            onChange={(value) => value && void change({ bmr_equation: value })}
          />
          <AppText variant="caption" tone="faint">
            Katch-McArdle is only used when you have entered or measured your body fat. With a
            tape estimate alone, Mifflin-St Jeor is used and the result says so.
          </AppText>
        </Card>
      ) : null}

      <Card>
        <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center' }}>
          <AppText variant="label" tone="faint">
            Server
          </AppText>
          {state.status === 'online' ? <Pill label="Connected" tone="success" /> : null}
          {state.status === 'offline' ? <Pill label="Not connected" tone="danger" /> : null}
        </View>
        <View style={{ gap: space.sm }}>
          <Row label="Address" value={API_URL.replace(/^https?:\/\//, '')} />
          {state.status === 'online' ? (
            <>
              <Row label="Version" value={state.health.version} />
              <Row label="Environment" value={state.health.environment} />
              <Row label="AI coach" value={state.health.coach_enabled ? 'On' : 'Off'} />
            </>
          ) : null}
        </View>
      </Card>

      <Button label="Sign out" variant="secondary" onPress={signOut} />
    </Screen>
  );
}
