import { useState } from 'react';
import { View } from 'react-native';

import { forge } from '@/api/forge';
import { describeError } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button } from '@/components/Card';
import { Chips, Notice, NumberField } from '@/components/Form';
import { parseNumber } from '@/lib/units';
import { useTheme } from '@/theme';

const SCORES = [1, 2, 3, 4, 5].map((n) => ({ value: n, label: String(n) }));

/** The light pre-workout check (science spec §4). Optional: skipping it changes nothing. */
export function ReadinessCheck({ onSaved, onSkip }: { onSaved: () => void; onSkip: () => void }) {
  const { space } = useTheme();
  const [sleep, setSleep] = useState('');
  const [quality, setQuality] = useState<number | null>(null);
  const [fatigue, setFatigue] = useState<number | null>(null);
  const [soreness, setSoreness] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const hours = parseNumber(sleep);
  const badHours = sleep !== '' && (hours == null || hours < 0 || hours > 24);

  async function save() {
    setBusy(true);
    setError(null);
    try {
      await forge.saveReadiness({
        sleep_hours: hours,
        sleep_quality: quality,
        fatigue,
        soreness,
        source: 'user_entered',
      });
      onSaved();
    } catch (caught) {
      setError(describeError(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <View style={{ gap: space.md }}>
      <AppText variant="label" tone="faint">
        Quick check before you start
      </AppText>
      <AppText tone="muted">
        {"If sleep or energy is poor, today's sets are trimmed and effort eased. It never cancels the session."}
      </AppText>
      <NumberField label="Sleep last night" unit="hours" value={sleep} onChangeText={setSleep} error={badHours ? 'Between 0 and 24' : null} optional />
      <Chips label="Sleep quality (1 poor, 5 great)" options={SCORES} value={quality} onChange={setQuality} optional />
      <Chips label="Tiredness (1 fresh, 5 exhausted)" options={SCORES} value={fatigue} onChange={setFatigue} optional />
      <Chips label="Soreness (1 none, 5 very)" options={SCORES} value={soreness} onChange={setSoreness} optional />
      {error ? <Notice tone="danger">{error}</Notice> : null}
      <View style={{ gap: space.sm }}>
        <Button
          label={busy ? 'Saving…' : 'Save check'}
          disabled={busy || badHours || (hours == null && quality == null && fatigue == null && soreness == null)}
          onPress={() => void save()}
        />
        <Button label="Skip today" variant="secondary" disabled={busy} onPress={onSkip} />
      </View>
    </View>
  );
}
