/**
 * Screening questions. Original wording written for FORGE (rule 15); the topics come from
 * science spec §2.1. NOT YET REVIEWED by a clinician: a launch blocker (science spec §10).
 *
 * The version strings and the order of questions are part of the API contract: the server
 * scores answers by position. Changing a question means a new version on both sides.
 * Answers are sent once, scored, and never stored. Only the outcome is kept.
 */

export interface Questionnaire {
  kind: 'parq' | 'scoff' | 'special_situation';
  version: string;
  questions: string[];
}

export const HEALTH_CHECK: Questionnaire = {
  kind: 'parq',
  version: 'parq-style-1',
  questions: [
    'Do you get pain or pressure in your chest, at rest or when you are active?',
    'In the past year, have you fainted or felt dizzy enough to lose your balance?',
    'Has a doctor told you that you have a heart condition or high blood pressure?',
    'Do you have a bone, joint or muscle problem that exercise could make worse?',
    'Do you have any other long-term medical condition that could affect exercising safely?',
    'Do you take prescribed medicine for your heart or blood pressure?',
    'Is there any other reason you should not exercise without medical advice?',
  ],
};

export const EATING_CHECK: Questionnaire = {
  kind: 'scoff',
  version: 'scoff-style-1',
  questions: [
    'Have you made yourself vomit after eating because you felt too full?',
    'Do you feel that your eating is out of your control?',
    'Have you lost a lot of weight quickly in the last three months (about 6 kg or more)?',
    'Do you see yourself as overweight even when others tell you that you are thin?',
    'Do thoughts about food take over much of your day?',
  ],
};

export const SPECIAL_SITUATIONS: Questionnaire = {
  kind: 'special_situation',
  version: 'special-situations-1',
  questions: [
    'Are you pregnant, or have you given birth in the last 12 months?',
    'Do you have diabetes and take medicine that lowers blood sugar, such as insulin?',
    'Have you been told you have kidney disease?',
    'Do you have heart disease, or high blood pressure that is not well controlled?',
    'Have you had surgery or a significant injury in the last 3 months?',
  ],
};
