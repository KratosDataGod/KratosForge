// Plain controls in the app's light shell (phone-boards sketch): brand orange only for the one main
// action and the selected tab. Text sizes follow the system's, so larger text settings apply.
import type { ReactNode } from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, View, type ViewStyle } from "react-native";

export const C = {
  brand: "#f8991c", text: "#1f1f1f", muted: "#5f5f5f", border: "#e2e2e2", canvas: "#f3f2f1", card: "#ffffff",
  ok: "#0e5c2a", okSoft: "#e7f4e8", warn: "#8a5300", warnSoft: "#fff4e5", err: "#a4262c", errSoft: "#fde7e9",
  info: "#0f548c", infoSoft: "#e8f1fb", dotOn: "#3a9b4a", dotOff: "#9a9a9a",
};

export type Link = "connecting" | "online" | "offline";

export function Header({ title, link, detail }: { title: string; link?: Link; detail?: string }) {
  return (
    <View style={s.top} accessibilityRole="header">
      {link ? (
        <View style={s.row}>
          <View style={[s.dot, { backgroundColor: link === "online" ? C.dotOn : C.dotOff }]} />
          <Text style={s.pc}>Your PC</Text>
          <Text style={s.small}>{detail ?? (link === "online" ? "· connected" : link === "connecting" ? "· connecting..." : "· not reachable")}</Text>
        </View>
      ) : null}
      <Text style={s.h1}>{title}</Text>
    </View>
  );
}

export function Card({ children, style }: { children: ReactNode; style?: ViewStyle }) {
  return <View style={[s.card, style]}>{children}</View>;
}

const TONE = {
  run: [C.infoSoft, C.info], ok: [C.okSoft, C.ok], fail: [C.errSoft, C.err], warn: [C.warnSoft, C.warn],
} as const;

export function Chip({ label, tone }: { label: string; tone: keyof typeof TONE }) {
  const [bg, fg] = TONE[tone];
  return <Text style={[s.chip, { backgroundColor: bg, color: fg }]}>{label}</Text>;
}

export function Bar({ value }: { value: number }) {
  return (
    <View style={s.bar} accessibilityRole="progressbar" accessibilityValue={{ min: 0, max: 100, now: Math.round(value * 100) }}>
      <View style={[s.barFill, { width: `${Math.round(value * 100)}%` }]} />
    </View>
  );
}

export function Button({ label, onPress, kind = "plain", disabled, busy, hint }: {
  label: string; onPress: () => void; kind?: "plain" | "main" | "danger"; disabled?: boolean; busy?: boolean; hint?: string;
}) {
  const color = kind === "danger" ? C.err : C.text;
  return (
    <Pressable accessibilityRole="button" accessibilityLabel={label} accessibilityHint={hint}
      accessibilityState={{ disabled: !!disabled || !!busy, busy: !!busy }} disabled={disabled || busy} onPress={onPress}
      style={({ pressed }) => [s.btn, kind === "main" && s.btnMain, kind === "danger" && { borderColor: C.err },
        (disabled || busy) && { opacity: 0.45 }, pressed && { opacity: 0.7 }]}>
      {busy ? <ActivityIndicator color={color} /> : <Text style={[s.btnText, { color }]}>{label}</Text>}
    </Pressable>
  );
}

export function Muted({ children, center }: { children: ReactNode; center?: boolean }) {
  return <Text style={[s.small, center && { textAlign: "center" }]}>{children}</Text>;
}

export function Row({ children, onPress, label }: { children: ReactNode; onPress?: () => void; label?: string }) {
  return onPress ? (
    <Pressable accessibilityRole="button" accessibilityLabel={label} onPress={onPress} style={({ pressed }) => [s.li, pressed && { opacity: 0.6 }]}>{children}</Pressable>
  ) : <View style={s.li}>{children}</View>;
}

export const TABS = ["Home", "Jobs", "Run", "Settings"] as const;
export type Tab = typeof TABS[number];

export function Tabs({ on, go }: { on: Tab; go: (t: Tab) => void }) {
  return (
    <View style={s.tabs} accessibilityRole="tablist">
      {TABS.map((t) => (
        <Pressable key={t} accessibilityRole="tab" accessibilityState={{ selected: t === on }} onPress={() => go(t)} style={s.tab}>
          <View style={[s.tabIcon, { backgroundColor: t === on ? C.brand : "#c9c9c9" }]} />
          <Text style={[s.tabText, t === on && { color: C.text, fontWeight: "600" }]}>{t}</Text>
        </Pressable>
      ))}
    </View>
  );
}

export const s = StyleSheet.create({
  screen: { flex: 1, backgroundColor: C.canvas },
  top: { backgroundColor: C.card, paddingHorizontal: 14, paddingTop: 14, paddingBottom: 10, borderBottomWidth: 1, borderBottomColor: C.border },
  row: { flexDirection: "row", alignItems: "center", gap: 8 },
  grow: { flex: 1, minWidth: 0 },
  dot: { width: 9, height: 9, borderRadius: 5 },
  pc: { fontWeight: "600", fontSize: 14, color: C.text },
  h1: { fontSize: 20, fontWeight: "700", marginTop: 6, color: C.text },
  body: { flex: 1, padding: 12, gap: 10 },
  card: { backgroundColor: C.card, borderWidth: 1, borderColor: C.border, borderRadius: 12, padding: 12 },
  b: { fontWeight: "600", color: C.text, fontSize: 15 },
  text: { color: C.text, fontSize: 15 },
  small: { color: C.muted, fontSize: 13 },
  chip: { fontSize: 12, borderRadius: 10, paddingHorizontal: 8, paddingVertical: 1, overflow: "hidden" },
  bar: { height: 6, borderRadius: 3, backgroundColor: "#e6e6e6", marginTop: 6, overflow: "hidden" },
  barFill: { height: 6, borderRadius: 3, backgroundColor: C.info },
  btn: { minHeight: 44, borderRadius: 10, borderWidth: 1, borderColor: C.text, backgroundColor: C.card, alignItems: "center", justifyContent: "center", paddingHorizontal: 12 },
  btnMain: { backgroundColor: C.brand, borderColor: C.brand },
  btnText: { fontWeight: "600", fontSize: 15 },
  li: { flexDirection: "row", alignItems: "center", gap: 8, paddingVertical: 10, borderBottomWidth: 1, borderBottomColor: "#f0f0f0", minHeight: 44 },
  tabs: { flexDirection: "row", backgroundColor: C.card, borderTopWidth: 1, borderTopColor: C.border, paddingTop: 6, paddingBottom: 12 },
  tab: { flex: 1, alignItems: "center", gap: 4, minHeight: 44 },
  tabIcon: { width: 16, height: 16, borderRadius: 4 },
  tabText: { fontSize: 11.5, color: C.muted },
  code: { fontSize: 28, fontWeight: "700", letterSpacing: 3, textAlign: "center", marginVertical: 6, color: C.text, fontVariant: ["tabular-nums"] },
  dl: { flexDirection: "row", gap: 10, paddingVertical: 2 },
  dt: { color: C.muted, fontSize: 13.5, width: 96 },
  dd: { color: C.text, fontSize: 13.5, flex: 1 },
  sheet: { backgroundColor: C.card, borderTopLeftRadius: 14, borderTopRightRadius: 14, padding: 14, gap: 8, marginHorizontal: -12, marginBottom: -12,
    shadowColor: "#000", shadowOpacity: 0.15, shadowRadius: 20, elevation: 8 },
});
