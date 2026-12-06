import { View } from 'react-native';

import { AppText } from '@/components/AppText';
import { Chips, ChoiceList, NumberField, type Choice } from '@/components/Form';
import { useTheme } from '@/theme';

import { heightCm, trainingAgeMonths, useDraft, type Draft } from './draft';

type Sex = NonNullable<Draft['sex']>;
type Activity = NonNullable<Draft['activity']>;
type Experience = NonNullable<Draft['experience']>;
type Goal = NonNullable<Draft['goal']>;
type Diet = NonNullable<Draft['diet']>;
type Region = NonNullable<Draft['region']>;

const SEX: Choice<Sex>[] = [
  { value: 'male', label: 'Male equation' },
  { value: 'female', label: 'Female equation' },
  { value: 'average', label: 'Average of both', detail: 'Uses the midpoint. Body-fat cannot be estimated from a tape with this option.' },
];

// Step guides are from the science spec §3. Self-reported activity runs high, so the copy
// asks people to round down.
const ACTIVITY: Choice<Activity>[] = [
  { value: 'sedentary', label: 'Mostly sitting', detail: 'Desk work, under about 5,000 steps a day' },
  { value: 'light', label: 'Lightly active', detail: 'About 5,000 to 7,500 steps a day' },
  { value: 'moderate', label: 'Moderately active', detail: 'About 7,500 to 10,000 steps a day' },
  { value: 'high', label: 'Very active', detail: 'Over 10,000 steps a day' },
  { value: 'very_high', label: 'Physically demanding job', detail: 'On your feet and lifting most of the day' },
];

const EXPERIENCE: Choice<Experience>[] = [
  { value: 'beginner', label: 'Beginner', detail: 'New to training, or returning after a long break' },
  { value: 'intermediate', label: 'Intermediate', detail: 'Training consistently and progressing steadily' },
  { value: 'advanced', label: 'Advanced', detail: 'Years of structured training; progress is slow and planned' },
];

const GOALS: Choice<Goal>[] = [
  { value: 'fat_loss', label: 'Lose fat', detail: 'A gentle deficit while keeping strength' },
  { value: 'muscle_gain', label: 'Build muscle', detail: 'A small surplus with progressive training' },
  { value: 'recomposition', label: 'Recomposition', detail: 'Around maintenance: lose fat and gain muscle slowly' },
  { value: 'maintenance', label: 'Stay where I am', detail: 'Keep weight steady and train well' },
  { value: 'athletic_performance', label: 'Athletic performance', detail: 'Speed, power and conditioning' },
  { value: 'mobility', label: 'Move better', detail: 'Mobility and general fitness' },
];

const DIETS: { value: Diet; label: string }[] = [
  { value: 'vegetarian', label: 'Vegetarian' },
  { value: 'eggetarian', label: 'Eggetarian' },
  { value: 'non_vegetarian', label: 'Non-vegetarian' },
  { value: 'vegan', label: 'Vegan' },
];

const REGIONS: { value: Region; label: string }[] = [
  { value: 'IN', label: 'India' },
  { value: 'ASIA', label: 'Elsewhere in Asia' },
  { value: 'OTHER', label: 'Somewhere else' },
];

const labels = <T extends string>(choices: { value: T; label: string }[]) =>
  Object.fromEntries(choices.map((choice) => [choice.value, choice.label])) as Record<T, string>;

/** The words shown for each stored value, so no screen ever prints a raw code. */
export const LABELS = {
  sex: labels(SEX),
  activity: labels(ACTIVITY),
  experience: labels(EXPERIENCE),
  goal: labels(GOALS),
  diet: labels(DIETS),
};

/** The BMI cut-off set each region defaults to (science spec §3). It can be changed later. */
export const REGION_CUTOFFS: Record<Region, 'who' | 'asian' | 'india'> = {
  IN: 'india',
  ASIA: 'asian',
  OTHER: 'who',
};

export function BasicsFields({ showErrors }: { showErrors: boolean }) {
  const { space } = useTheme();
  const { draft, update } = useDraft();
  const heightInvalid = showErrors && heightCm(draft) === null;
  return (
    <>
      <Chips
        label="Units"
        options={[
          { value: 'metric', label: 'kg, cm' },
          { value: 'imperial', label: 'lb, ft' },
        ]}
        value={draft.unitSystem}
        onChange={(value) => value && update({ unitSystem: value })}
      />
      {draft.unitSystem === 'metric' ? (
        <NumberField
          label="Height"
          unit="cm"
          value={draft.heightCm}
          onChangeText={(heightCm) => update({ heightCm })}
          error={heightInvalid ? 'Enter a height between 100 and 250 cm.' : null}
        />
      ) : (
        <View style={{ gap: space.xs }}>
          <View style={{ flexDirection: 'row', gap: space.sm }}>
            <NumberField label="Height, feet" unit="ft" value={draft.heightFt} onChangeText={(heightFt) => update({ heightFt })} />
            <NumberField label="Inches" unit="in" value={draft.heightIn} onChangeText={(heightIn) => update({ heightIn })} />
          </View>
          {heightInvalid ? (
            <AppText variant="caption" tone="danger">
              Enter a height between 3 ft 4 in and 8 ft 2 in.
            </AppText>
          ) : null}
        </View>
      )}
      <ChoiceList
        label="Energy equation"
        choices={SEX}
        value={draft.sex}
        onChange={(sex) => update({ sex })}
      />
      <AppText variant="caption" tone="faint">
        This only selects a constant in the equation that estimates your energy needs. It is
        not shown anywhere else.
      </AppText>
    </>
  );
}

export function TrainingFields({ showErrors }: { showErrors: boolean }) {
  const { space } = useTheme();
  const { draft, update } = useDraft();
  return (
    <>
      <ChoiceList
        label="Experience"
        choices={EXPERIENCE}
        value={draft.experience}
        onChange={(experience) => update({ experience })}
      />
      <View style={{ gap: space.xs }}>
        <AppText variant="label" tone="muted">
          Training consistently for
        </AppText>
        <View style={{ flexDirection: 'row', gap: space.sm }}>
          <NumberField
            label="Years"
            unit="y"
            maxLength={2}
            keyboardType="number-pad"
            value={draft.trainingYears}
            onChangeText={(trainingYears) => update({ trainingYears })}
          />
          <NumberField
            label="Months"
            unit="m"
            maxLength={2}
            keyboardType="number-pad"
            value={draft.trainingMonths}
            onChangeText={(trainingMonths) => update({ trainingMonths })}
          />
        </View>
        {showErrors && trainingAgeMonths(draft) === null ? (
          <AppText variant="caption" tone="danger">
            Use whole numbers, with months from 0 to 11. Leave both empty if you are just starting.
          </AppText>
        ) : (
          <AppText variant="caption" tone="faint">
            Leave empty if you are just starting.
          </AppText>
        )}
      </View>
      <ChoiceList
        label="Daily activity, outside training"
        choices={ACTIVITY}
        value={draft.activity}
        onChange={(activity) => update({ activity })}
      />
      <AppText variant="caption" tone="faint">
        If you are between two, choose the lower one. Your planned training is already counted,
        so workouts are never added on top.
      </AppText>
      <Chips
        label="Training days a week"
        optional
        options={[2, 3, 4, 5, 6].map((value) => ({ value, label: String(value) }))}
        value={draft.days}
        onChange={(days) => update({ days })}
      />
      <Chips
        label="Minutes per session"
        optional
        options={[30, 45, 60, 75, 90].map((value) => ({ value, label: String(value) }))}
        value={draft.minutes}
        onChange={(minutes) => update({ minutes })}
      />
    </>
  );
}

export function GoalFields({ weightLossBlocked }: { weightLossBlocked: string | null }) {
  const { draft, update } = useDraft();
  const goals = GOALS.map((goal) =>
    goal.value === 'fat_loss' && weightLossBlocked
      ? { ...goal, unavailable: true, detail: weightLossBlocked }
      : goal,
  );
  return (
    <>
      <ChoiceList label="Main goal" choices={goals} value={draft.goal} onChange={(goal) => update({ goal })} />
      <Chips label="How you eat" optional options={DIETS} value={draft.diet} onChange={(diet) => update({ diet })} />
      <Chips label="Where you live" optional options={REGIONS} value={draft.region} onChange={(region) => update({ region })} />
      <AppText variant="caption" tone="faint">
        Where you live sets which BMI ranges are shown by default. You can change that in Settings.
      </AppText>
    </>
  );
}
