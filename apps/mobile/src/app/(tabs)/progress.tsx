import { MilestoneState } from '@/components/MilestoneState';
import { Screen } from '@/components/Screen';

export default function ProgressScreen() {
  return (
    <Screen eyebrow="Trends" title="Progress">
      <MilestoneState
        icon="stats-chart"
        milestone="M5"
        summary="Strength, volume and consistency over time"
        arriving={[
          'Next-session suggestions with the evidence behind them',
          'Estimated one-rep max, shown as an estimate',
          'Personal records and weekly volume per muscle',
          'Consistency view across weeks',
        ]}
        principle="Recommendations come from fixed rules you can read, each with its reason and the sessions it was based on. Warm-up sets never count."
      />
    </Screen>
  );
}
