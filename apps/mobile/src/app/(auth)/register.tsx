import { router } from 'expo-router';
import { useState } from 'react';
import { View } from 'react-native';

import { ApiError } from '@/api/client';
import { forge } from '@/api/forge';
import { describeError, useSession } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Checkbox, Notice, TextField } from '@/components/Form';
import { StepScreen } from '@/components/StepScreen';
import { useTheme } from '@/theme';

const MIN_PASSWORD = 10;

/** A real calendar date as YYYY-MM-DD, or null. 31 February is not a date. */
function isoDate(day: string, month: string, year: string): string | null {
  if (!/^\d{1,2}$/.test(day) || !/^\d{1,2}$/.test(month) || !/^\d{4}$/.test(year)) return null;
  const [d, m, y] = [Number(day), Number(month), Number(year)];
  const date = new Date(Date.UTC(y, m - 1, d));
  if (date.getUTCFullYear() !== y || date.getUTCMonth() !== m - 1 || date.getUTCDate() !== d) return null;
  return `${year}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
}

export default function Register() {
  const { space } = useTheme();
  const { reload } = useSession();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [day, setDay] = useState('');
  const [month, setMonth] = useState('');
  const [year, setYear] = useState('');
  const [terms, setTerms] = useState(false);
  const [health, setHealth] = useState(false);
  const [marketing, setMarketing] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [ageBlocked, setAgeBlocked] = useState<string | null>(null);
  const [passwordLeft, setPasswordLeft] = useState(false);

  const dateOfBirth = isoDate(day, month, year);
  const dateTyped = day !== '' && month !== '' && year.length === 4;
  const passwordShort = passwordLeft && password !== '' && password.length < MIN_PASSWORD;
  const ready =
    email.includes('@') && password.length >= MIN_PASSWORD && dateOfBirth !== null && terms && health;

  async function submit() {
    if (!dateOfBirth) return;
    setBusy(true);
    setError(null);
    try {
      await forge.register({ email: email.trim(), password, dateOfBirth, marketing });
      await reload();
    } catch (caught) {
      if (caught instanceof ApiError && caught.code === 'age_restricted') setAgeBlocked(caught.message);
      else setError(describeError(caught));
      setBusy(false);
    }
  }

  if (ageBlocked) {
    return (
      <StepScreen title="FORGE is for adults" primary={{ label: 'Back to start', onPress: () => router.dismissAll() }}>
        <Notice tone="warning" title="We can’t create an account for you yet">
          {ageBlocked}
        </Notice>
        <AppText tone="muted">
          Training and nutrition advice for under-18s should come from a parent, a coach or a
          doctor who knows you.
        </AppText>
      </StepScreen>
    );
  }

  return (
    <StepScreen
      title="Create your account"
      intro="You need to be 18 or over. Your date of birth is used to check that and to estimate your energy needs."
      primary={{ label: 'Create account', onPress: () => void submit(), busy, disabled: !ready }}
      onBack={() => router.back()}
    >
      {error ? (
        <Notice tone="danger" title="Could not create the account">
          {error}
        </Notice>
      ) : null}
      <TextField
        label="Email"
        value={email}
        onChangeText={setEmail}
        keyboardType="email-address"
        textContentType="username"
        autoComplete="email"
      />
      <TextField
        label="Password"
        value={password}
        onChangeText={setPassword}
        secureTextEntry
        textContentType="newPassword"
        autoComplete="new-password"
        onBlur={() => setPasswordLeft(true)}
        hint={`At least ${MIN_PASSWORD} characters. A few unrelated words work well.`}
        error={passwordShort ? `Use at least ${MIN_PASSWORD} characters.` : null}
      />
      <View style={{ gap: space.xs }}>
        <View style={{ flexDirection: 'row', gap: space.sm }}>
          <TextField label="Day" value={day} onChangeText={setDay} keyboardType="number-pad" maxLength={2} placeholder="DD" />
          <TextField label="Month" value={month} onChangeText={setMonth} keyboardType="number-pad" maxLength={2} placeholder="MM" />
          <TextField label="Year" value={year} onChangeText={setYear} keyboardType="number-pad" maxLength={4} placeholder="YYYY" />
        </View>
        {dateTyped && !dateOfBirth ? (
          <AppText variant="caption" tone="danger">
            That is not a real date. Check the day and month.
          </AppText>
        ) : (
          <AppText variant="caption" tone="faint">
            Date of birth
          </AppText>
        )}
      </View>

      <Notice title="Draft terms">
        The terms and privacy policy are still drafts and have not had legal review. This is a
        pre-release build.
      </Notice>
      <Checkbox checked={terms} onChange={setTerms} accessibilityLabel="I accept the draft terms of use">
        <AppText>I accept the terms of use (draft 1).</AppText>
      </Checkbox>
      <Checkbox
        checked={health}
        onChange={setHealth}
        accessibilityLabel="I agree to FORGE storing and using my health and fitness data"
      >
        <AppText>
          I agree to FORGE storing my health and fitness data (such as weight, measurements and
          training) and using it only to provide the app to me.
        </AppText>
        <AppText variant="caption" tone="muted">
          You can export or delete all of it at any time in Settings.
        </AppText>
      </Checkbox>
      <Checkbox checked={marketing} onChange={setMarketing} accessibilityLabel="Optional: send me product news by email">
        <AppText>Send me product news by email.</AppText>
        <AppText variant="caption" tone="muted">
          Optional
        </AppText>
      </Checkbox>
    </StepScreen>
  );
}
