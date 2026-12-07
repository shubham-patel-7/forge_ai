import { useState } from 'react';
import { ActivityIndicator, View } from 'react-native';

import { ApiError } from '@/api/client';
import { forge, type CoachMessage, type Insight, type PendingAction } from '@/api/forge';
import { describeError } from '@/auth/session';
import { AppText } from '@/components/AppText';
import { Button, Card, Pill } from '@/components/Card';
import { Chips, Notice, TextField } from '@/components/Form';
import { Screen } from '@/components/Screen';
import { useLoad } from '@/lib/useLoad';
import { useTheme } from '@/theme';
import { pullServerExercises } from '@/workout/runtime';

type CoachData =
  | { off: true }
  | { off: false; suggestions: string[]; plan: Insight[]; waiting: PendingAction[] };

async function loadCoach(): Promise<CoachData> {
  try {
    const [status, plan, actions] = await Promise.all([
      forge.coachStatus(),
      forge.coachPlan(),
      forge.coachActions(),
    ]);
    const shown = new Set(plan.map((item) => item.proposed_action?.id));
    return {
      off: false,
      suggestions: status.suggestions,
      plan,
      waiting: actions.filter((action) => !shown.has(action.id)),
    };
  } catch (caught) {
    if (caught instanceof ApiError && caught.code === 'coach_off') return { off: true };
    throw caught;
  }
}

type Line = { key: string; asked: string } | { key: string; reply: CoachMessage };

export default function CoachScreen() {
  const { colors, space } = useTheme();
  const { data, error, loading, refreshing, reload } = useLoad(loadCoach);
  const [lines, setLines] = useState<Line[]>([]);
  const [conversation, setConversation] = useState<string | null>(null);
  const [draft, setDraft] = useState('');
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState<string | null>(null);

  async function ask(message: string) {
    const text = message.trim();
    if (!text || sending) return;
    setSending(true);
    setSendError(null);
    setLines((now) => [...now, { key: `q${now.length}`, asked: text }]);
    setDraft('');
    try {
      const answer = await forge.askCoach(text, conversation);
      setConversation(answer.conversation_id);
      setLines((now) => [...now, { key: answer.reply.id, reply: answer.reply }]);
    } catch (caught) {
      setSendError(describeError(caught));
    } finally {
      setSending(false);
    }
  }

  return (
    <Screen eyebrow="Guidance" title="Coach" refreshing={refreshing} onRefresh={() => void reload()}>
      {loading ? <ActivityIndicator color={colors.textMuted} accessibilityLabel="Loading" /> : null}
      {error ? (
        <Notice tone="danger" title="Could not load the coach">
          {error}
        </Notice>
      ) : null}

      {data?.off ? (
        <Notice title="The coach is switched off">
          Workouts, food logging and the calculators work as usual.
        </Notice>
      ) : null}

      {data && !data.off ? (
        <>
          {data.plan.length > 0 ? (
            <Card>
              <AppText variant="label" tone="faint">
                For you today
              </AppText>
              {data.plan.map((item) => (
                <InsightRow key={item.reason_code} item={item} />
              ))}
            </Card>
          ) : null}

          {data.waiting.length > 0 ? (
            <Card>
              <AppText variant="label" tone="faint">
                Waiting for your decision
              </AppText>
              {data.waiting.map((action) => (
                <Proposal key={action.id} initial={action} />
              ))}
            </Card>
          ) : null}

          {lines.map((line) =>
            'asked' in line ? (
              <View
                key={line.key}
                style={{
                  alignSelf: 'flex-end',
                  maxWidth: '85%',
                  padding: space.md,
                  borderRadius: 14,
                  backgroundColor: colors.accentMuted,
                }}
              >
                <AppText>{line.asked}</AppText>
              </View>
            ) : (
              <Reply key={line.key} message={line.reply} />
            ),
          )}
          {sending ? <ActivityIndicator color={colors.textMuted} accessibilityLabel="The coach is answering" /> : null}
          {sendError ? (
            <Notice tone="danger" title="No answer">
              {sendError}
            </Notice>
          ) : null}

          <Chips
            label="Try asking"
            options={data.suggestions.map((s) => ({ value: s, label: s }))}
            value={null}
            onChange={(picked) => picked && void ask(picked)}
          />
          <TextField
            label="Ask the coach"
            value={draft}
            onChangeText={setDraft}
            returnKeyType="send"
            onSubmitEditing={() => void ask(draft)}
            maxLength={4000}
          />
          <Button label="Send" onPress={() => void ask(draft)} disabled={sending || !draft.trim()} />
        </>
      ) : null}

      <AppText variant="caption" tone="faint" style={{ textAlign: 'center' }}>
        The coach explains your own data and never diagnoses. For pain, illness or medication, see a
        professional.
      </AppText>
    </Screen>
  );
}

const SEVERITY = {
  safety: { label: 'Important', tone: 'danger' },
  review: { label: 'Review', tone: 'accent' },
  info: null,
} as const;

function InsightRow({ item }: { item: Insight }) {
  const { space } = useTheme();
  const badge = SEVERITY[item.severity];
  return (
    <View style={{ gap: space.xs }}>
      <View style={{ flexDirection: 'row', gap: space.sm, alignItems: 'center', flexWrap: 'wrap' }}>
        <AppText variant="bodyStrong">{item.title}</AppText>
        {badge ? <Pill label={badge.label} tone={badge.tone} /> : null}
      </View>
      <AppText tone="muted">{item.body}</AppText>
      {item.proposed_action ? <Proposal initial={item.proposed_action} /> : null}
    </View>
  );
}

function Reply({ message }: { message: CoachMessage }) {
  const sources = message.cards
    .filter((card) => card.tool.startsWith('get_'))
    .map((card) => card.tool.replace(/^get_/, '').replaceAll('_', ' '));
  return (
    <Card>
      <Pill label={message.mode === 'llm' ? 'AI coach' : 'Rules coach'} tone="estimate" />
      <AppText>{message.content}</AppText>
      {sources.length > 0 ? (
        <AppText variant="caption" tone="faint">
          From your data: {[...new Set(sources)].join(', ')}
        </AppText>
      ) : null}
      {message.proposed_actions.map((action) => (
        <Proposal key={action.id} initial={action} />
      ))}
    </Card>
  );
}

/** A change the coach suggests. Nothing happens until the user confirms; the server re-checks
 * every safety rail at that moment. */
function Proposal({ initial }: { initial: PendingAction }) {
  const { space } = useTheme();
  const [action, setAction] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function decide(confirm: boolean) {
    setBusy(true);
    setError(null);
    try {
      const decided = await forge.decideAction(action.id, confirm);
      setAction(decided);
      // The phone keeps its own copy of a live workout; take the swapped exercise from the server.
      if (decided.status === 'confirmed' && decided.action_type === 'exercise_swap') await pullServerExercises();
    } catch (caught) {
      setError(describeError(caught));
    } finally {
      setBusy(false);
    }
  }

  const result = action.result ?? {};
  const notices = Array.isArray(result.rail_notices)
    ? (result.rail_notices as { message: string }[]).map((notice) => notice.message)
    : [];
  return (
    <View style={{ gap: space.sm }}>
      <AppText variant="bodyStrong">{action.summary}</AppText>
      {action.status === 'pending' ? (
        <View style={{ flexDirection: 'row', gap: space.sm }}>
          <View style={{ flex: 1 }}>
            <Button label="Confirm" onPress={() => void decide(true)} disabled={busy} />
          </View>
          <View style={{ flex: 1 }}>
            <Button label="Decline" variant="secondary" onPress={() => void decide(false)} disabled={busy} />
          </View>
        </View>
      ) : (
        <AppText tone={action.status === 'confirmed' ? 'success' : 'muted'}>
          {{
            confirmed: 'Done.',
            declined: 'Declined. Nothing changed.',
            expired: 'This suggestion expired. Nothing changed.',
            failed: `Not applied: ${typeof result.message === 'string' ? result.message : 'something changed since.'}`,
          }[action.status]}
        </AppText>
      )}
      {notices.map((notice) => (
        <AppText key={notice} variant="caption" tone="warning">
          {notice}
        </AppText>
      ))}
      {error ? (
        <AppText variant="caption" tone="danger">
          {error}
        </AppText>
      ) : null}
    </View>
  );
}
