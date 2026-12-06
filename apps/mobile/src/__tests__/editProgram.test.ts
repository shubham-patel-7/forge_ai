import type { Program } from '@/api/forge';
import { draftSlot, move, toWrite } from '@/features/editProgram';

const slot = (id: string) => ({
  id,
  intent: id,
  category: 'accessory',
  allowed_patterns: [],
  logging_modality: 'load_reps',
  prescription: { sets: 2, rep_min: 8, rir_target: null },
  resolved_exercise: { id: `ex-${id}` },
});
const day = { day_index: 0, title: 'A', intensity_tag: 'moderate', optional: false, slots: [slot('a'), slot('b')] };
const program = {
  name: 'P',
  category: 'strength',
  current_version: {
    weeks: [1, 2].map((n) => ({ week_number: n, phase_name: 'x', days: [day] })),
  },
} as unknown as Program;

it('changes only the edited day, keeps exercises pinned and drops null fields', () => {
  const reordered = move(day.slots.map((s) => draftSlot(s as never)), 1, -1);
  const body = toWrite(program, 2, 0, reordered);
  const ids = body.weeks.map((w) => w.days[0]?.slots?.map((s) => s.exercise_id));
  expect(ids).toEqual([
    ['ex-a', 'ex-b'],
    ['ex-b', 'ex-a'],
  ]);
  expect(body.weeks[0]?.days[0]?.slots?.[0]?.prescription).toEqual({ sets: 2, rep_min: 8 });
});

it('does not move past either end', () => {
  expect(move([1, 2], 0, -1)).toEqual([1, 2]);
  expect(move([1, 2], 1, 1)).toEqual([1, 2]);
});
