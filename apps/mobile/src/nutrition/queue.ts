import type { Schemas } from '@forge/api-client';

import { deviceTimezone, localDate } from '@/api/forge';
import { uuid7 } from '@/lib/uuid';
import { queueFoodLog } from '@/workout/runtime';

type Entry = Omit<Schemas['FoodLogInput'], 'id' | 'client_op_id' | 'local_date' | 'timezone'>;

/** Logs food through the offline outbox. Ids are made here, so a retry can never double it. */
export function logFood(entry: Entry): Promise<void> {
  return queueFoodLog({ id: uuid7(), client_op_id: uuid7(), local_date: localDate(), timezone: deviceTimezone(), ...entry });
}
