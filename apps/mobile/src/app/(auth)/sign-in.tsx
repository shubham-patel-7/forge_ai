import { router } from 'expo-router';
import { useState } from 'react';

import { forge } from '@/api/forge';
import { describeError, useSession } from '@/auth/session';
import { Notice, TextField } from '@/components/Form';
import { StepScreen } from '@/components/StepScreen';

export default function SignIn() {
  const { reload } = useSession();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      await forge.login(email.trim(), password);
      await reload();
    } catch (caught) {
      setError(describeError(caught));
      setBusy(false);
    }
  }

  return (
    <StepScreen
      title="Welcome back"
      intro="Sign in with the email and password you registered with."
      primary={{
        label: 'Sign in',
        onPress: () => void submit(),
        busy,
        disabled: email.trim() === '' || password === '',
      }}
      onBack={() => router.back()}
    >
      {error ? (
        <Notice tone="danger" title="Could not sign in">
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
        returnKeyType="next"
      />
      <TextField
        label="Password"
        value={password}
        onChangeText={setPassword}
        secureTextEntry
        textContentType="password"
        autoComplete="current-password"
        returnKeyType="go"
        onSubmitEditing={() => void submit()}
      />
    </StepScreen>
  );
}
