import { CameraView, useCameraPermissions } from 'expo-camera';
import { router, useLocalSearchParams } from 'expo-router';
import { useRef, useState } from 'react';
import { View } from 'react-native';

import { ApiError } from '@/api/client';
import { forge, type MealSlot } from '@/api/forge';
import { describeError } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button } from '@/components/Card';
import { Notice, TextField } from '@/components/Form';
import { Screen } from '@/components/Screen';
import { cleanBarcode } from '@/nutrition/model';
import { useTheme } from '@/theme';

export default function ScanScreen() {
  const { radius } = useTheme();
  const { slot } = useLocalSearchParams<{ slot?: MealSlot }>();
  const [permission, requestPermission] = useCameraPermissions();
  const [code, setCode] = useState('');
  const [problem, setProblem] = useState<string | null>(null);
  const [looking, setLooking] = useState(false);
  const busy = useRef(false);

  async function lookUp(raw: string) {
    const clean = cleanBarcode(raw);
    if (!clean) return setProblem('A barcode is 8 to 14 digits.');
    if (busy.current) return;
    busy.current = true;
    setLooking(true);
    setProblem(null);
    try {
      const food = await forge.barcode(clean);
      router.replace({ pathname: '/nutrition/food/[id]', params: { id: food.id, slot: slot ?? 'lunch', method: 'barcode' } });
    } catch (caught) {
      setProblem(
        caught instanceof ApiError && caught.code === 'barcode_not_found'
          ? 'Not found with full nutrition data. You can create it from the label.'
          : describeError(caught),
      );
    } finally {
      busy.current = false;
      setLooking(false);
    }
  }

  return (
    <Screen eyebrow="Add food" title="Scan a barcode" onBack={() => router.back()}>
      {permission?.granted ? (
        <View style={{ height: 260, borderRadius: radius.lg, overflow: 'hidden' }}>
          <CameraView
            style={{ flex: 1 }}
            barcodeScannerSettings={{ barcodeTypes: ['ean13', 'ean8', 'upc_a', 'upc_e', 'itf14'] }}
            onBarcodeScanned={looking ? undefined : ({ data }) => void lookUp(data)}
          />
        </View>
      ) : (
        <Button label="Use the camera" variant="secondary" onPress={() => void requestPermission()} />
      )}
      <AppText variant="caption" tone="faint">
        Only the barcode number is sent to look the product up (Open Food Facts). The camera image stays on your phone.
      </AppText>
      <TextField
        label="Or type the number"
        value={code}
        onChangeText={setCode}
        keyboardType="number-pad"
        maxLength={17}
        onSubmitEditing={() => void lookUp(code)}
      />
      {problem ? <Notice tone="warning">{problem}</Notice> : null}
      <Button label={looking ? 'Looking up…' : 'Look up'} onPress={() => void lookUp(code)} disabled={looking || !code} />
      {problem?.startsWith('Not found') ? (
        <Button
          label="Create it from the label"
          variant="secondary"
          onPress={() => router.replace({ pathname: '/nutrition/custom-food', params: { barcode: cleanBarcode(code) ?? '' } })}
        />
      ) : null}
    </Screen>
  );
}
