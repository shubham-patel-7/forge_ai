import * as Crypto from 'expo-crypto';

/** RFC 9562 UUIDv7: time-ordered, so ids made on the phone sort the way the server's do (ADR 0002). */
export function uuid7(now: number = Date.now(), random: (n: number) => Uint8Array = Crypto.getRandomValues.bind(null, new Uint8Array(10)) as never): string {
  const bytes = new Uint8Array(16);
  const rnd = random(10);
  for (let i = 0; i < 6; i += 1) bytes[i] = Math.floor(now / 2 ** (8 * (5 - i))) & 0xff;
  bytes.set(rnd.subarray(0, 10), 6);
  bytes[6] = ((bytes[6] ?? 0) & 0x0f) | 0x70;
  bytes[8] = ((bytes[8] ?? 0) & 0x3f) | 0x80;
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}
