import { forge } from '@/api/forge';
import { pullChanges, startWorkoutRuntime, stopWorkoutRuntime } from '@/workout/runtime';

jest.mock('expo-notifications', () => ({ setNotificationHandler: jest.fn() }));

const mockJson = new Map<string, unknown>();
jest.mock('@/db/local', () => ({
  LocalStore: {
    open: async (userId: string) => ({
      userId,
      latest: async () => null,
      pendingCount: async () => 0,
      rejections: async () => [],
      pending: async () => [],
      getJson: async (key: string) => mockJson.get(key) ?? null,
      setJson: async (key: string, value: unknown) => void mockJson.set(key, value),
    }),
  },
}));

jest.mock('@/api/forge', () => ({
  forge: { syncChanges: jest.fn(), activeWorkout: jest.fn() },
  localDate: () => '2026-12-07',
  deviceTimezone: () => 'Asia/Kolkata',
}));

const feed = forge.syncChanges as jest.Mock;
const active = forge.activeWorkout as jest.Mock;
const change = (resource: string) => ({ resource, id: 'x', local_date: '2026-12-07' });

beforeEach(async () => {
  mockJson.clear();
  feed.mockReset().mockResolvedValue({ changes: [], next_cursor: null, has_more: false });
  active.mockReset().mockResolvedValue(null);
  await startWorkoutRuntime('user-1');
  await new Promise((r) => setTimeout(r, 0)); // let the start-up pull finish
  feed.mockClear();
  active.mockClear();
});

afterEach(() => stopWorkoutRuntime());

test('pages through the feed, keeps the last cursor and refetches a changed workout', async () => {
  feed
    .mockResolvedValueOnce({ changes: [change('food_log')], next_cursor: 'c1', has_more: true })
    .mockResolvedValueOnce({ changes: [change('workout_session')], next_cursor: 'c2', has_more: false });
  await pullChanges();
  expect(feed.mock.calls).toEqual([[null], ['c1']]);
  expect(mockJson.get('sync_cursor')).toBe('c2');
  expect(active).toHaveBeenCalled();
});

test('changes to food or weight do not touch the workout', async () => {
  mockJson.set('sync_cursor', 'c2');
  feed.mockResolvedValueOnce({ changes: [change('weight_log')], next_cursor: 'c3', has_more: false });
  await pullChanges();
  expect(feed).toHaveBeenCalledWith('c2');
  expect(active).not.toHaveBeenCalled();
});
