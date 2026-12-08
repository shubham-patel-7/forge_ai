// EAS runs this before installing (package.json "eas-build-pre-install").
// Without a hosted API a store build talks to localhost on the user's phone and nothing works.
const profile = process.env.EAS_BUILD_PROFILE;
const url = process.env.EXPO_PUBLIC_API_URL ?? '';

if (profile === 'production' && !/^https:\/\/(?!localhost|127\.|\[::1\])[^/]+/.test(url)) {
  console.error(
    `EXPO_PUBLIC_API_URL must be the hosted HTTPS API for a production build (got "${url}").\n` +
      'Set it with: npx eas-cli@latest env:set --name EXPO_PUBLIC_API_URL --value https://... ' +
      '--environment production --visibility plaintext',
  );
  process.exit(1);
}
