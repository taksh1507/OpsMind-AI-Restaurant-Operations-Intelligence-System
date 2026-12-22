import type { ReactNode } from 'react'
import { ActivityIndicator, Pressable, RefreshControl, ScrollView, StyleSheet, Text, TextInput, View, type TextInputProps } from 'react-native'
import { colors, radius, space, TOUCH } from '../lib/theme'

export function Screen({ children, refreshing, onRefresh, footer }: { children: ReactNode; refreshing?: boolean; onRefresh?: () => void; footer?: ReactNode }) {
  return (
    <View style={styles.screen}>
      <ScrollView
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={styles.content}
        refreshControl={onRefresh ? <RefreshControl refreshing={!!refreshing} onRefresh={onRefresh} /> : undefined}>
        {children}
      </ScrollView>
      {footer && <View style={styles.footer}>{footer}</View>}
    </View>
  )
}

export const Card = ({ children, dark }: { children: ReactNode; dark?: boolean }) => <View style={[styles.card, dark && styles.cardDark]}>{children}</View>
export const Title = ({ children }: { children: ReactNode }) => <Text accessibilityRole="header" style={styles.title}>{children}</Text>
export const Heading = ({ children }: { children: ReactNode }) => <Text accessibilityRole="header" style={styles.heading}>{children}</Text>
export const Body = ({ children, muted, bold, alert }: { children: ReactNode; muted?: boolean; bold?: boolean; alert?: boolean }) => (
  <Text style={[styles.body, muted && { color: colors.muted }, bold && { fontWeight: '700' }, alert && { color: colors.alert, fontWeight: '700' }]}>{children}</Text>
)

export function Button({ title, onPress, tone = 'dark', disabled, busy }: { title: string; onPress: () => void; tone?: 'dark' | 'lime' | 'plain' | 'danger'; disabled?: boolean; busy?: boolean }) {
  const background = { dark: colors.charcoal, lime: colors.lime, plain: colors.surface, danger: '#FBE9E9' }[tone]
  const color = { dark: colors.white, lime: colors.charcoal, plain: colors.text, danger: colors.alert }[tone]
  return (
    <Pressable accessibilityRole="button" accessibilityState={{ disabled: !!(disabled || busy) }} disabled={disabled || busy} onPress={onPress}
      style={({ pressed }) => [styles.button, { backgroundColor: background, opacity: disabled ? 0.45 : pressed ? 0.8 : 1 }, tone === 'plain' && styles.outlined]}>
      {busy ? <ActivityIndicator color={color} /> : <Text style={[styles.buttonText, { color }]}>{title}</Text>}
    </Pressable>
  )
}

export function Chip({ title, selected, onPress, disabled }: { title: string; selected?: boolean; onPress: () => void; disabled?: boolean }) {
  return (
    <Pressable accessibilityRole="button" accessibilityState={{ selected, disabled }} onPress={onPress} disabled={disabled}
      style={[styles.chip, selected && styles.chipOn, disabled && { opacity: 0.4 }]}>
      <Text style={[styles.chipText, selected && { color: colors.lime }]}>{title}</Text>
    </Pressable>
  )
}

export const ChipRow = ({ children }: { children: ReactNode }) => (
  <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: space.sm }}>{children}</ScrollView>
)
export const Wrap = ({ children }: { children: ReactNode }) => <View style={styles.wrap}>{children}</View>

export function Input({ label, ...props }: TextInputProps & { label: string }) {
  return (
    <View style={{ gap: space.xs }}>
      <Text style={styles.label}>{label}</Text>
      <TextInput accessibilityLabel={label} placeholderTextColor={colors.muted} {...props} style={[styles.input, props.style]} />
    </View>
  )
}

export function Row({ left, right, bold }: { left: ReactNode; right: ReactNode; bold?: boolean }) {
  return (
    <View style={styles.row}>
      <Text style={[styles.body, styles.rowLeft, bold && { fontWeight: '800' }]}>{left}</Text>
      <Text style={[styles.body, { fontWeight: bold ? '800' : '600' }]}>{right}</Text>
    </View>
  )
}

export const Loading = () => <ActivityIndicator accessibilityLabel="Loading" color={colors.charcoal} style={{ padding: space.xl }} />

export function Failed({ error, retry }: { error: unknown; retry?: () => void }) {
  return (
    <Card>
      <Body alert>{error instanceof Error ? error.message : 'Something went wrong.'}</Body>
      {retry && <Button title="Try again" onPress={retry} />}
    </Card>
  )
}

export const Empty = ({ title, hint }: { title: string; hint: string }) => (
  <Card><Heading>{title}</Heading><Body muted>{hint}</Body></Card>
)

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: colors.background },
  content: { padding: space.lg, gap: space.md, width: '100%', maxWidth: 640, alignSelf: 'center' },
  footer: { padding: space.lg, gap: space.sm, backgroundColor: colors.surface, borderTopWidth: 1, borderColor: colors.line },
  card: { backgroundColor: colors.surface, borderRadius: radius.lg, padding: space.lg, gap: space.sm, borderWidth: 1, borderColor: colors.line },
  cardDark: { backgroundColor: colors.charcoal, borderColor: colors.charcoal },
  title: { fontSize: 28, fontWeight: '800', color: colors.text },
  heading: { fontSize: 18, fontWeight: '800', color: colors.text },
  body: { fontSize: 15, lineHeight: 21, color: colors.text },
  label: { fontSize: 13, fontWeight: '700', color: colors.text },
  input: { minHeight: TOUCH, borderWidth: 1, borderColor: colors.line, borderRadius: radius.sm, paddingHorizontal: space.md, backgroundColor: colors.white, color: colors.text, fontSize: 16 },
  button: { minHeight: TOUCH, borderRadius: radius.pill, alignItems: 'center', justifyContent: 'center', paddingHorizontal: space.xl },
  outlined: { borderWidth: 1, borderColor: colors.line },
  buttonText: { fontSize: 15, fontWeight: '800' },
  chip: { minHeight: 44, justifyContent: 'center', paddingHorizontal: space.lg, borderRadius: radius.pill, backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.line },
  chipOn: { backgroundColor: colors.charcoal, borderColor: colors.charcoal },
  chipText: { fontWeight: '700', color: colors.text },
  wrap: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  row: { flexDirection: 'row', justifyContent: 'space-between', gap: space.md },
  rowLeft: { flex: 1 },
})
