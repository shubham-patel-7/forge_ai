import { Stack } from 'expo-router';
import { StatusBar } from 'expo-status-bar';
import { ActivityIndicator, View } from 'react-native';

import { API_URL } from '@/api/forge';
import { SessionProvider, useSession, useSignOut } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button } from '@/components/Card';
import { useTheme } from '@/theme';

/** Shown while the stored session is checked, or when the server cannot be reached. */
function Gate() {
  const { colors, space } = useTheme();
  const { phase, reload } = useSession();
  const signOut = useSignOut();
  return (
    <View
      style={{
        flex: 1,
        backgroundColor: colors.background,
        alignItems: 'center',
        justifyContent: 'center',
        padding: space.xl,
        gap: space.lg,
      }}
    >
      <AppText variant="display">FORGE</AppText>
      {phase === 'loading' ? (
        <ActivityIndicator color={colors.textMuted} accessibilityLabel="Loading" />
      ) : (
        <>
          <AppText variant="heading" style={{ textAlign: 'center' }}>
            Can’t reach the server
          </AppText>
          <AppText tone="muted" style={{ textAlign: 'center' }}>
            You are still signed in. FORGE could not connect to {API_URL}, so nothing is shown
            rather than something that might be out of date.
          </AppText>
          <View style={{ alignSelf: 'stretch', gap: space.sm }}>
            <Button label="Try again" onPress={() => void reload()} />
            <Button label="Sign out" variant="secondary" onPress={signOut} />
          </View>
        </>
      )}
    </View>
  );
}

function Routes() {
  const { colors } = useTheme();
  const { phase } = useSession();
  if (phase === 'loading' || phase === 'unreachable') return <Gate />;
  const ready = phase === 'ready';
  return (
    <Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.background } }}>
      <Stack.Protected guard={phase === 'signedOut'}>
        <Stack.Screen name="(auth)" />
      </Stack.Protected>
      <Stack.Protected guard={phase === 'onboarding'}>
        <Stack.Screen name="(onboarding)" />
      </Stack.Protected>
      <Stack.Protected guard={ready}>
        <Stack.Screen name="(tabs)" />
        <Stack.Screen name="history" />
        <Stack.Screen name="assessment" />
        <Stack.Screen name="settings" />
        <Stack.Screen name="equipment" />
        <Stack.Screen name="exercises" />
        <Stack.Screen name="programs" />
        <Stack.Screen name="nutrition" />
      </Stack.Protected>
      {/* Declared last so a signed-in person lands on the tabs; with no signal it is the only way in. */}
      <Stack.Protected guard={ready || phase === 'offline'}>
        <Stack.Screen name="workout" />
      </Stack.Protected>
    </Stack>
  );
}

export default function RootLayout() {
  const { scheme } = useTheme();
  return (
    <SessionProvider>
      <StatusBar style={scheme === 'dark' ? 'light' : 'dark'} />
      <Routes />
    </SessionProvider>
  );
}
