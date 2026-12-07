import { cleanBarcode, gramsFor, groupBySlot, macroLine, share, slotForHour } from '@/nutrition/model';

describe('amounts', () => {
  it('a serving count times its grams, or typed grams within limits', () => {
    expect(gramsFor({ grams: 40 }, 2.5, null)).toBe(100);
    expect(gramsFor({ grams: 40 }, 0, 500)).toBeNull();
    expect(gramsFor(null, null, 150)).toBe(150);
    expect(gramsFor(null, null, 0)).toBeNull();
    expect(gramsFor(null, null, 6000)).toBeNull();
  });
});

describe('barcodes', () => {
  it('accepts 8 to 14 digits and ignores spaces', () => {
    expect(cleanBarcode('8901 2345 67890')).toBe('8901234567890');
    expect(cleanBarcode('1234567')).toBeNull();
    expect(cleanBarcode('12345abc')).toBeNull();
  });
});

describe('display', () => {
  it('formats macros as whole numbers', () => {
    expect(macroLine({ calories_kcal: 2104.6, protein_g: 140.4, carbs_g: 250, fat_g: 60.5 })).toBe(
      '2,105 kcal · P 140 g · C 250 g · F 61 g',
    );
  });

  it('caps progress so an overshoot still draws', () => {
    expect(share(500, 2000)).toBe(0.25);
    expect(share(4000, 2000)).toBe(1.5);
    expect(share(10, 0)).toBe(0);
  });

  it('groups entries in meal order and skips empty meals', () => {
    const groups = groupBySlot([{ meal_slot: 'dinner' }, { meal_slot: 'breakfast' }, { meal_slot: 'dinner' }]);
    expect(groups.map((g) => [g.slot, g.entries.length])).toEqual([
      ['breakfast', 1],
      ['dinner', 2],
    ]);
  });

  it('suggests a meal by the hour', () => {
    expect([7, 13, 17, 20].map(slotForHour)).toEqual(['breakfast', 'lunch', 'snack', 'dinner']);
  });
});
