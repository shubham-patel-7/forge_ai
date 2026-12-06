import { MilestoneState } from '@/components/MilestoneState';
import { Screen } from '@/components/Screen';

export default function NutritionScreen() {
  return (
    <Screen eyebrow="Fuel" title="Nutrition">
      <MilestoneState
        icon="restaurant"
        milestone="M6 and M7"
        summary="Calorie and macro targets, food logging and meal plans"
        arriving={[
          'Calorie and macro calculator with clear source labels',
          'Weight trend and a maintenance estimate that learns from your logs',
          'Food log in grams with household measures such as roti and katori',
          'Meal plans that respect allergies and diet type',
        ]}
        principle="Targets are calculated and labelled as estimates, with safety floors that cannot be switched off. Weight is read as a trend, never a single weigh-in."
      />
    </Screen>
  );
}
