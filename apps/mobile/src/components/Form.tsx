import Ionicons from '@expo/vector-icons/Ionicons';
import * as Haptics from 'expo-haptics';
import { Children, useState, type ComponentProps, type ReactNode } from 'react';
import { Pressable, TextInput, View, type TextInputProps } from 'react-native';

import { useTheme } from '@/theme';

import { AppText } from './AppText';

interface FieldProps extends Omit<TextInputProps, 'style' | 'onChange'> {
  label: string;
  value: string;
  onChangeText: (text: string) => void;
  /** Shown after the number, e.g. "kg". */
  unit?: string;
  hint?: string;
  error?: string | null;
  optional?: boolean;
}

/** Labelled text input. The label is always visible; a placeholder is never the only cue. */
export function TextField({ label, unit, hint, error, optional, ...input }: FieldProps) {
  const { colors, radius, space, touchTarget, type } = useTheme();
  const [focused, setFocused] = useState(false);
  const border = error ? colors.danger : focused ? colors.accent : colors.border;
  return (
    <View style={{ gap: space.xs, flex: 1 }}>
      <AppText variant="label" tone="muted">
        {label}
        {optional ? ' · optional' : ''}
      </AppText>
      <View
        style={{
          flexDirection: 'row',
          alignItems: 'center',
          minHeight: touchTarget + 4,
          borderRadius: radius.md,
          borderWidth: 1.5,
          borderColor: border,
          backgroundColor: colors.surface,
          paddingHorizontal: space.lg,
        }}
      >
        <TextInput
          accessibilityLabel={unit ? `${label}, ${unit}` : label}
          placeholderTextColor={colors.textFaint}
          selectionColor={colors.accent}
          autoCapitalize="none"
          autoCorrect={false}
          {...input}
          onFocus={(event) => {
            setFocused(true);
            input.onFocus?.(event);
          }}
          onBlur={(event) => {
            setFocused(false);
            input.onBlur?.(event);
          }}
          style={{
            flex: 1,
            color: colors.text,
            fontSize: type.body.fontSize,
            paddingVertical: space.md,
            fontVariant: ['tabular-nums'],
          }}
        />
        {unit ? <AppText tone="faint">{unit}</AppText> : null}
      </View>
      {error ? (
        <AppText variant="caption" tone="danger" accessibilityLiveRegion="polite">
          {error}
        </AppText>
      ) : hint ? (
        <AppText variant="caption" tone="faint">
          {hint}
        </AppText>
      ) : null}
    </View>
  );
}

export function NumberField(props: FieldProps) {
  return <TextField keyboardType="decimal-pad" inputMode="decimal" maxLength={6} {...props} />;
}

export interface Choice<T extends string> {
  value: T;
  label: string;
  detail?: string;
  /** Shown but not selectable, with the reason in `detail`. */
  unavailable?: boolean;
}

interface ChoiceListProps<T extends string> {
  label?: string;
  choices: Choice<T>[];
  value: T | null;
  onChange: (value: T) => void;
}

/** Single choice as full-width rows: easy to hit, and each option can explain itself. */
export function ChoiceList<T extends string>({ label, choices, value, onChange }: ChoiceListProps<T>) {
  const { colors, radius, space, touchTarget } = useTheme();
  return (
    <View accessibilityRole="radiogroup" style={{ gap: space.sm }}>
      {label ? (
        <AppText variant="label" tone="muted">
          {label}
        </AppText>
      ) : null}
      {choices.map((choice) => {
        const selected = choice.value === value;
        return (
          <Pressable
            key={choice.value}
            accessibilityRole="radio"
            accessibilityState={{ selected, disabled: !!choice.unavailable }}
            accessibilityLabel={choice.detail ? `${choice.label}. ${choice.detail}` : choice.label}
            disabled={choice.unavailable}
            onPress={() => {
              void Haptics.selectionAsync();
              onChange(choice.value);
            }}
            style={({ pressed }) => ({
              minHeight: touchTarget + 4,
              flexDirection: 'row',
              alignItems: 'center',
              gap: space.md,
              paddingHorizontal: space.lg,
              paddingVertical: space.md,
              borderRadius: radius.md,
              borderWidth: 1.5,
              borderColor: selected ? colors.accent : colors.border,
              backgroundColor: selected ? colors.accentMuted : colors.surface,
              opacity: choice.unavailable ? 0.45 : pressed ? 0.8 : 1,
            })}
          >
            <Ionicons
              name={selected ? 'radio-button-on' : 'radio-button-off'}
              size={22}
              color={selected ? colors.accent : colors.textFaint}
            />
            <View style={{ flex: 1 }}>
              <AppText variant="bodyStrong">{choice.label}</AppText>
              {choice.detail ? (
                <AppText variant="caption" tone="muted">
                  {choice.detail}
                </AppText>
              ) : null}
            </View>
          </Pressable>
        );
      })}
    </View>
  );
}

interface ChipsProps<T extends string | number> {
  label: string;
  options: { value: T; label: string }[];
  value: T | null;
  onChange: (value: T | null) => void;
  optional?: boolean;
}

/** Compact single choice for short numeric options. Tapping the selected chip clears it. */
export function Chips<T extends string | number>({ label, options, value, onChange, optional }: ChipsProps<T>) {
  const { colors, radius, space, touchTarget } = useTheme();
  return (
    <View style={{ gap: space.sm }}>
      <AppText variant="label" tone="muted">
        {label}
        {optional ? ' · optional' : ''}
      </AppText>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm }}>
        {options.map((option) => {
          const selected = option.value === value;
          return (
            <Pressable
              key={String(option.value)}
              accessibilityRole="button"
              accessibilityState={{ selected }}
              accessibilityLabel={`${label}: ${option.label}`}
              onPress={() => {
                void Haptics.selectionAsync();
                onChange(selected && optional ? null : option.value);
              }}
              style={{
                minHeight: touchTarget,
                minWidth: touchTarget + 8,
                paddingHorizontal: space.lg,
                alignItems: 'center',
                justifyContent: 'center',
                borderRadius: radius.pill,
                borderWidth: 1.5,
                borderColor: selected ? colors.accent : colors.border,
                backgroundColor: selected ? colors.accentMuted : colors.surface,
              }}
            >
              <AppText variant="bodyStrong" tone={selected ? 'accent' : 'default'}>
                {option.label}
              </AppText>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

interface YesNoProps {
  number: number;
  question: string;
  value: boolean | null;
  onChange: (value: boolean) => void;
}

/** One screening question. Neither answer is pre-selected and neither is styled as "good". */
export function YesNo({ number, question, value, onChange }: YesNoProps) {
  const { colors, radius, space, touchTarget } = useTheme();
  const option = (answer: boolean, text: string) => {
    const selected = value === answer;
    return (
      <Pressable
        accessibilityRole="radio"
        accessibilityState={{ selected }}
        accessibilityLabel={`${text}. ${question}`}
        onPress={() => {
          void Haptics.selectionAsync();
          onChange(answer);
        }}
        style={{
          flex: 1,
          minHeight: touchTarget,
          alignItems: 'center',
          justifyContent: 'center',
          borderRadius: radius.md,
          borderWidth: 1.5,
          borderColor: selected ? colors.text : colors.border,
          backgroundColor: selected ? colors.surfaceRaised : 'transparent',
        }}
      >
        <AppText variant="bodyStrong" tone={selected ? 'default' : 'muted'}>
          {text}
        </AppText>
      </Pressable>
    );
  };
  return (
    <View
      accessibilityRole="radiogroup"
      style={{
        gap: space.md,
        padding: space.lg,
        borderRadius: radius.lg,
        borderWidth: 1,
        borderColor: colors.border,
        backgroundColor: colors.surface,
      }}
    >
      <View style={{ flexDirection: 'row', gap: space.md }}>
        <AppText variant="bodyStrong" tone="faint">
          {number}
        </AppText>
        <AppText style={{ flex: 1 }}>{question}</AppText>
      </View>
      <View style={{ flexDirection: 'row', gap: space.sm }}>
        {option(false, 'No')}
        {option(true, 'Yes')}
      </View>
    </View>
  );
}

interface CheckboxProps {
  checked: boolean;
  onChange: (checked: boolean) => void;
  children: ReactNode;
  accessibilityLabel: string;
}

export function Checkbox({ checked, onChange, children, accessibilityLabel }: CheckboxProps) {
  const { colors, space, touchTarget } = useTheme();
  return (
    <Pressable
      accessibilityRole="checkbox"
      accessibilityState={{ checked }}
      accessibilityLabel={accessibilityLabel}
      onPress={() => {
        void Haptics.selectionAsync();
        onChange(!checked);
      }}
      style={{ flexDirection: 'row', gap: space.md, minHeight: touchTarget, alignItems: 'flex-start' }}
    >
      <Ionicons
        name={checked ? 'checkbox' : 'square-outline'}
        size={26}
        color={checked ? colors.accent : colors.textFaint}
      />
      <View style={{ flex: 1, paddingTop: 2 }}>{children}</View>
    </Pressable>
  );
}

type NoticeTone = 'info' | 'warning' | 'danger' | 'success';

interface NoticeProps {
  tone?: NoticeTone;
  title?: string;
  children: ReactNode;
}

/** A message that must not be missed. Carries an icon and a title, never colour alone. */
export function Notice({ tone = 'info', title, children }: NoticeProps) {
  const { colors, radius, space } = useTheme();
  const palette: Record<NoticeTone, { color: string; icon: ComponentProps<typeof Ionicons>['name'] }> = {
    info: { color: colors.estimate, icon: 'information-circle' },
    warning: { color: colors.warning, icon: 'alert-circle' },
    danger: { color: colors.danger, icon: 'warning' },
    success: { color: colors.success, icon: 'checkmark-circle' },
  };
  const { color, icon } = palette[tone];
  return (
    <View
      accessibilityRole={tone === 'danger' || tone === 'warning' ? 'alert' : 'summary'}
      style={{
        flexDirection: 'row',
        gap: space.md,
        padding: space.lg,
        borderRadius: radius.lg,
        borderWidth: 1,
        borderColor: color,
        backgroundColor: colors.surface,
      }}
    >
      <Ionicons name={icon} size={22} color={color} />
      <View style={{ flex: 1, gap: space.xs }}>
        {title ? <AppText variant="bodyStrong">{title}</AppText> : null}
        {Children.toArray(children).every((c) => typeof c === 'string' || typeof c === 'number') ? (
          <AppText tone="muted">{children}</AppText>
        ) : (
          children
        )}
      </View>
    </View>
  );
}
