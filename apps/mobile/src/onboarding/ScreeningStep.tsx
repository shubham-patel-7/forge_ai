import { useState } from 'react';

import { forge, type ScreeningResult } from '@/api/forge';
import { describeError } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Notice, YesNo } from '@/components/Form';
import { StepScreen } from '@/components/StepScreen';

import type { Questionnaire } from './questions';

interface Props {
  questionnaire: Questionnaire;
  step?: { current: number; total: number };
  title: string;
  intro: string;
  onDone: () => void;
  onBack?: () => void;
}

/**
 * One safety screen. Answers are sent once to be scored and are not stored anywhere, on
 * the phone or the server. If the result changes what FORGE can offer, the person is told
 * exactly what and why, and has to acknowledge it before moving on (science spec §2.1).
 */
export function ScreeningStep({ questionnaire, step, title, intro, onDone, onBack }: Props) {
  const [answers, setAnswers] = useState<(boolean | null)[]>(() => questionnaire.questions.map(() => null));
  const [results, setResults] = useState<ScreeningResult[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const complete = answers.every((answer) => answer !== null);

  async function send(acknowledged: boolean): Promise<ScreeningResult[] | null> {
    setBusy(true);
    setError(null);
    try {
      return await forge.submitScreening({
        kind: questionnaire.kind,
        questionnaire_version: questionnaire.version,
        answers: answers.map((answer) => answer === true),
        acknowledged,
      });
    } catch (caught) {
      setError(describeError(caught));
      return null;
    } finally {
      setBusy(false);
    }
  }

  async function submit() {
    const outcome = await send(false);
    if (!outcome) return;
    if (outcome.some((result) => result.restrictions.length > 0)) setResults(outcome);
    else onDone();
  }

  async function acknowledge() {
    if (await send(true)) onDone();
  }

  if (results) {
    return (
      <StepScreen
        step={step}
        title="Please read this"
        primary={{ label: 'I understand', onPress: () => void acknowledge(), busy }}
        secondary={{ label: 'Change my answers', onPress: () => setResults(null) }}
      >
        {error ? <Notice tone="danger">{error}</Notice> : null}
        {results.map((result) => (
          <Notice key={result.outcome} tone="warning" title="What this means in FORGE">
            {result.message}
          </Notice>
        ))}
        <AppText variant="caption" tone="faint">
          FORGE does not diagnose anything. Your answers were used once to decide this and were
          not saved. You can retake this check at any time in Settings.
        </AppText>
      </StepScreen>
    );
  }

  return (
    <StepScreen
      step={step}
      title={title}
      intro={intro}
      primary={{ label: 'Continue', onPress: () => void submit(), busy, disabled: !complete }}
      onBack={onBack}
    >
      {error ? <Notice tone="danger">{error}</Notice> : null}
      {questionnaire.questions.map((question, index) => (
        <YesNo
          key={question}
          number={index + 1}
          question={question}
          value={answers[index] ?? null}
          onChange={(value) => setAnswers((prev) => prev.map((old, i) => (i === index ? value : old)))}
        />
      ))}
      <AppText variant="caption" tone="faint">
        Only the result is kept, never your individual answers.
      </AppText>
    </StepScreen>
  );
}
