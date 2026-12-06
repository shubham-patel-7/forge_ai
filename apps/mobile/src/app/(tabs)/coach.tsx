import { MilestoneState } from '@/components/MilestoneState';
import { Screen } from '@/components/Screen';

export default function CoachScreen() {
  return (
    <Screen eyebrow="Guidance" title="Coach">
      <MilestoneState
        icon="chatbubble-ellipses"
        milestone="M8"
        summary="An AI coach that explains your data"
        arriving={[
          'Answers grounded in your own workouts and logs',
          'Suggested changes you approve or decline',
          'Plain-language reasons for every recommendation',
          'A clear handover to a professional for medical questions',
        ]}
        principle="The coach uses only numbers the app has calculated, proposes changes for you to confirm, and never diagnoses. Everything else in the app works without it."
      />
    </Screen>
  );
}
