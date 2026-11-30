// The six PoC screens (phone-boards sketch, approved 2026-11-30): Scan, Home, Jobs, Job details, Run
// and Settings. Every screen names the PC, and nothing shows as done until the PC confirms it.
import { CameraView, useCameraPermissions } from "expo-camera";
import * as Device from "expo-device";
import { useRef, useState } from "react";
import { Alert, FlatList, Platform, RefreshControl, ScrollView, Text, View } from "react-native";
import { CompanionError, pair, type Paired } from "../out/client.js";
import { newRequestId } from "../out/protocol.js";
import * as v from "../out/view.js";
import { confirmItsYou, dial, now, usePoll, type Pc } from "./pc";
import { Bar, Button, C, Card, Chip, Header, Muted, Row, s } from "./ui";

// ---------- 1 Scan

export function ScanScreen({ onPaired }: { onPaired: (p: Paired) => void }) {
  const [permission, ask] = useCameraPermissions();
  const [code, setCode] = useState("");
  const [problem, setProblem] = useState("");
  const busy = useRef(false);
  const [scanning, setScanning] = useState(true);

  const scanned = async (data: string) => {
    if (busy.current) return;
    busy.current = true;
    setScanning(false);
    setProblem("");
    try {
      const name = Device.deviceName || Device.modelName || "A phone";
      const p = await pair(dial, data, name, Platform.OS === "ios" ? "ios" : "android", setCode);
      onPaired(p);
    } catch (err) {
      setCode("");
      setProblem(err instanceof Error ? err.message : String(err));
    } finally {
      busy.current = false;
    }
  };

  return (
    <View style={s.screen}>
      <Header title="Pair a PC" />
      <View style={s.body}>
        {!permission ? null : !permission.granted ? (
          <Card>
            <Text style={s.text}>The camera reads the pairing code your PC shows. Nothing else is recorded.</Text>
            <View style={{ height: 10 }} />
            <Button label="Allow the camera" kind="main" onPress={ask} />
          </Card>
        ) : scanning ? (
          <View style={{ height: 260, borderRadius: 12, overflow: "hidden", backgroundColor: "#2b2b2b" }}>
            <CameraView style={{ flex: 1 }} facing="back" barcodeScannerSettings={{ barcodeTypes: ["qr"] }}
              onBarcodeScanned={({ data }) => { scanned(data); }} accessibilityLabel="Camera, pointed at the pairing code" />
          </View>
        ) : null}
        <Muted>On your PC, open Settings &gt; Mobile companion and choose Pair a phone. Point the camera at the code.</Muted>
        {code ? (
          <Card>
            <Text style={s.small}>Compare this code with your PC</Text>
            <Text style={s.code} accessibilityLabel={`Code ${code.split("").join(" ")}`}>{code.slice(0, 3)} {code.slice(3)}</Text>
            <Muted>Waiting for your PC to allow this phone...</Muted>
          </Card>
        ) : null}
        {problem ? (
          <Card>
            <Text style={[s.text, { color: C.err }]}>{problem}</Text>
            <View style={{ height: 10 }} />
            <Button label="Scan again" onPress={() => { setProblem(""); setScanning(true); }} />
          </Card>
        ) : null}
      </View>
    </View>
  );
}

// ---------- 2 Home

function runsOf(a: { result?: Record<string, unknown> }): v.Run[] {
  return (a.result?.runs as v.Run[]) || [];
}

export function HomeScreen({ pc, openRun, openTab }: { pc: Pc; openRun: (id: string) => void; openTab: (t: "Run") => void }) {
  const active = usePoll(pc, (p) => p.call("companion_list_runs", { active_only: true, limit: 50 }), 5000, runsOf);
  const allowed = usePoll(pc, (p) => p.call("companion_list_runnable"), 30000, (a) => (a.result?.items as v.Allowed[]) || []);
  const ready = (allowed.data || []).filter((i) => i.state === "ready").length;
  const t = now();
  const runs = active.data || [];
  return (
    <View style={s.screen}>
      <Header title="Home" link={pc.link} detail={offlineDetail(pc, t)} />
      <ScrollView contentContainerStyle={s.body}>
        <Card>
          <View style={s.row}>
            <Text style={[s.b, s.grow]}>{active.data === null ? "Checking..." : runs.length === 1 ? "1 run active" : `${runs.length} runs active`}</Text>
            {runs.length ? <Chip label="Running" tone="run" /> : null}
          </View>
          <Muted>{pc.link === "online" ? `Updated ${v.ago(pc.lastSeen, t)}` : `Last seen ${v.ago(pc.lastSeen, t)}`}</Muted>
        </Card>
        {runs.length ? (
          <Card style={{ paddingVertical: 4 }}>
            {runs.map((r) => (
              <Row key={r.id} onPress={() => openRun(r.id)} label={`${r.name}, ${v.stateOf(r).label}`}>
                <View style={s.grow}>
                  <Text style={s.b} numberOfLines={1}>{r.name}</Text>
                  {v.fraction(r) !== null ? <Bar value={v.fraction(r)!} /> : null}
                </View>
                <Muted>{v.duration(r.seconds)}</Muted>
              </Row>
            ))}
          </Card>
        ) : null}
        <Card>
          <Row onPress={() => openTab("Run")} label="Allowed items">
            <View style={s.grow}>
              <Text style={s.b}>Allowed items</Text>
              <Muted>{allowed.data === null ? "Checking..." : `${ready} ready to start from this phone`}</Muted>
            </View>
            <Text style={s.small}>›</Text>
          </Row>
        </Card>
        {pc.link !== "online" ? <Card><Muted>Your PC can't be reached, so nothing can start. This shows when it was last seen.</Muted></Card> : null}
        {active.error ? <Muted>{active.error}</Muted> : null}
      </ScrollView>
    </View>
  );
}

function offlineDetail(pc: Pc, t: number): string | undefined {
  if (pc.link === "offline") return pc.lastSeen ? `· not reachable, last seen ${v.ago(pc.lastSeen, t)}` : "· not reachable";
  return undefined;
}

// ---------- 3 Jobs

export function JobsScreen({ pc, openRun }: { pc: Pc; openRun: (id: string) => void }) {
  const runs = usePoll(pc, (p) => p.call("companion_list_runs", { limit: 50 }), 10000, runsOf);
  const t = now();
  return (
    <View style={s.screen}>
      <Header title="Jobs" link={pc.link} detail={offlineDetail(pc, t)} />
      <FlatList contentContainerStyle={s.body} data={runs.data || []} keyExtractor={(r) => r.id}
        refreshControl={<RefreshControl refreshing={runs.refreshing} onRefresh={runs.refresh} />}
        ListEmptyComponent={<Muted center>{runs.data === null ? "Checking..." : "No runs on your PC yet."}</Muted>}
        ListFooterComponent={<Muted center>Pull down to refresh.{pc.lastSeen ? ` Updated ${v.ago(pc.lastSeen, t)}.` : ""}{runs.error ? ` ${runs.error}` : ""}</Muted>}
        renderItem={({ item: r }) => (
          <Card style={{ paddingVertical: 4 }}>
            <Row onPress={() => openRun(r.id)} label={`${r.name}, ${v.stateOf(r).label}`}>
              <View style={s.grow}>
                <Text style={s.b} numberOfLines={1}>{r.name}</Text>
                <Muted>{v.engineLabel(r.engine)} · {v.subline(r, t)}</Muted>
                {v.ACTIVE.has(r.state) && v.fraction(r) !== null ? <Bar value={v.fraction(r)!} /> : null}
              </View>
              <Chip label={v.stateOf(r).label} tone={v.stateOf(r).tone} />
            </Row>
          </Card>
        )} />
    </View>
  );
}

// ---------- 4 Job details

export function JobScreen({ pc, id, canRun, back }: { pc: Pc; id: string; canRun: boolean; back: () => void }) {
  const run = usePoll(pc, (p) => p.call("companion_get_run", { id }), 3000, (a) => a.result as unknown as v.Run);
  const [asking, setAsking] = useState(false);
  const [said, setSaid] = useState("");
  const requestId = useRef("");
  const r = run.data;
  const t = now();

  const cancel = async () => {
    setSaid("");
    const me = await confirmItsYou("Cancel this run on your PC");
    if (!me.ok) return setSaid(me.message);
    requestId.current ||= newRequestId(); // a retry of this tap is the same request: the PC does it once
    setAsking(true);
    try {
      const a = await pc.command("companion_cancel_run", { id }, requestId.current);
      requestId.current = "";
      setSaid(a.ok ? "Your PC is cancelling it." : v.errorText(a.error));
      await run.refresh();
    } catch (err) {
      setSaid(`${err instanceof Error ? err.message : String(err)} Try again: it won't be cancelled twice.`);
    } finally {
      setAsking(false);
    }
  };

  return (
    <View style={s.screen}>
      <Header title={r?.name || "Run"} link={pc.link} detail={offlineDetail(pc, t)} />
      <ScrollView contentContainerStyle={s.body}>
        <Button label="‹ Back" onPress={back} />
        {!r ? <Muted>{run.error || "Checking..."}</Muted> : (
          <>
            <Card>
              <View style={s.row}>
                <Chip label={v.stateOf(r).label} tone={v.stateOf(r).tone} />
                <View style={s.grow} />
                <Muted>{v.progressText(r)}</Muted>
              </View>
              {v.fraction(r) !== null ? <Bar value={v.fraction(r)!} /> : null}
              <View style={{ marginTop: 10 }}>
                {r.started ? <Dl term="Started" value={v.clock(r.started)} /> : null}
                {r.seconds !== null ? <Dl term={v.ACTIVE.has(r.state) ? "Running for" : "Took"} value={v.duration(r.seconds, true)} /> : null}
                {r.ended ? <Dl term="Ended" value={v.clock(r.ended)} /> : null}
                <Dl term="Engine" value={v.engineLabel(r.engine)} />
              </View>
            </Card>
            {r.message ? <Card><Text style={s.text}>{r.message}</Text></Card> : null}
            {r.can_cancel && canRun ? (
              <>
                <Button label={asking ? "Asking your PC to cancel..." : "Cancel on your PC"} kind="danger" busy={asking}
                  disabled={pc.link !== "online"} onPress={cancel} />
                <Muted center>Asks for Face ID or your passcode first.</Muted>
              </>
            ) : r.can_cancel ? <Muted center>This phone can only monitor, so it can't cancel.</Muted> : null}
            {said ? <Card><Text style={s.text}>{said}</Text></Card> : null}
          </>
        )}
      </ScrollView>
    </View>
  );
}

function Dl({ term, value }: { term: string; value: string }) {
  return <View style={s.dl}><Text style={s.dt}>{term}</Text><Text style={s.dd}>{value}</Text></View>;
}

// ---------- 5 Run

export function RunScreen({ pc, canRun }: { pc: Pc; canRun: boolean }) {
  const items = usePoll(pc, (p) => p.call("companion_list_runnable"), 15000, (a) => (a.result?.items as v.Allowed[]) || []);
  const [picked, setPicked] = useState<v.Allowed | null>(null);
  const [asking, setAsking] = useState(false);
  const [said, setSaid] = useState("");
  const requestId = useRef("");
  const t = now();

  const start = async (item: v.Allowed) => {
    setSaid("");
    const me = await confirmItsYou(`Start ${item.name} on your PC`);
    if (!me.ok) return setSaid(me.message);
    requestId.current ||= newRequestId();
    setAsking(true);
    try {
      const a = await pc.command("companion_start_saved", { item_id: item.id }, requestId.current);
      requestId.current = "";
      setSaid(a.ok ? `Your PC started ${item.name}. It shows under Jobs.` : v.errorText(a.error));
      if (a.ok) setPicked(null);
      await items.refresh();
    } catch (err) {
      setSaid(`${err instanceof Error ? err.message : String(err)} Try again: it won't start twice.`);
    } finally {
      setAsking(false);
    }
  };

  return (
    <View style={s.screen}>
      <Header title="Run" link={pc.link} detail={offlineDetail(pc, t)} />
      <View style={s.body}>
        <Muted>Allowed from phone on your PC</Muted>
        {!canRun ? <Card><Muted>This phone can only monitor. To start items from it, remove it on your PC and pair it again with Monitor and run allowed items.</Muted></Card> : null}
        <Card style={{ paddingVertical: 4 }}>
          {items.data === null ? <Muted>{items.error || "Checking..."}</Muted> : !items.data.length
            ? <Muted>Nothing is allowed yet. On your PC, turn on Allow from phone for a schedule.</Muted>
            : items.data.map((i) => (
              <Row key={i.id} label={`${i.name}, ${i.state === "ready" ? "ready" : "off"}`}
                onPress={canRun && i.state === "ready" ? () => { setSaid(""); setPicked(i); } : undefined}>
                <View style={s.grow}>
                  <Text style={s.b} numberOfLines={1}>{i.name}</Text>
                  {v.allowedProblem(i) ? <Muted>{v.allowedProblem(i)}</Muted> : null}
                </View>
                <Chip label={i.state === "ready" ? "Ready" : "Off"} tone={i.state === "ready" ? "ok" : "warn"} />
              </Row>
            ))}
        </Card>
        {said ? <Card><Text style={s.text}>{said}</Text></Card> : null}
        <View style={{ flex: 1 }} />
        {picked ? (
          <View style={s.sheet}>
            <Text style={s.b}>{picked.name}</Text>
            <Muted>Runs on your PC, as it does on a schedule.</Muted>
            <Button label={asking ? "Asking your PC to start it..." : "Start on your PC"} kind="main" busy={asking}
              disabled={pc.link !== "online"} onPress={() => start(picked)} />
            <Muted center>Asks for Face ID or your passcode first.</Muted>
            <Button label="Not now" onPress={() => setPicked(null)} />
          </View>
        ) : null}
      </View>
    </View>
  );
}

// ---------- 6 Settings

export function SettingsScreen({ pc, paired, unpair }: { pc: Pc; paired: Paired; unpair: () => void }) {
  const day = (at: number) => new Date(at * 1000).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
  const ask = () => Alert.alert("Unpair from your PC?", "This phone forgets your PC. Remove it on the PC too, under Settings > Mobile companion.", [
    { text: "Cancel", style: "cancel" }, { text: "Unpair", style: "destructive", onPress: unpair }]);
  return (
    <View style={s.screen}>
      <Header title="Settings" link={pc.link} detail={offlineDetail(pc, now())} />
      <View style={s.body}>
        <Card>
          <Dl term="This phone" value={paired.name} />
          <Dl term="May" value={paired.grant === "monitor_and_run" ? "Monitor and run allowed items" : "Monitor only"} />
          <Dl term="Paired" value={day(paired.pairedAt)} />
          <Dl term="Ends" value={day(paired.expiresAt)} />
          <View style={{ height: 8 }} />
          <Muted>To change what this phone may do, pair it again from the PC.</Muted>
        </Card>
        <Card><Muted>Preview for developers. Connects over your network, directly or through a relay you run. Its keys are kept in this phone's secure storage.</Muted></Card>
        <View style={{ flex: 1 }} />
        <Button label="Unpair from your PC" kind="danger" onPress={ask} />
        <Muted center>This phone forgets your PC. Remove it on the PC too.</Muted>
      </View>
    </View>
  );
}

export function RefusedScreen({ message, unpair }: { message: string; unpair: () => void }) {
  return (
    <View style={s.screen}>
      <Header title="Not paired" />
      <View style={s.body}>
        <Card><Text style={s.text}>{message}</Text></Card>
        <Button label="Pair again" kind="main" onPress={unpair} />
      </View>
    </View>
  );
}

export { CompanionError };
