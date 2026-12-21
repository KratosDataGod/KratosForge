// KratosForge Mobile, the PoC companion (MC-007): pairs with the PC from its QR code, then shows
// Home, Jobs, Run and Settings. A developer preview for Expo Go; never released.
import { useEffect, useState } from "react";
import { SafeAreaView, StatusBar, View } from "react-native";
import type { Paired } from "../out/client.js";
import { now, usePc } from "./pc";
import { HomeScreen, JobScreen, JobsScreen, RefusedScreen, RunScreen, ScanScreen, SettingsScreen } from "./screens";
import { forgetPaired, readPaired, writePaired } from "./store";
import { C, Tabs, type Tab } from "./ui";

export default function App() {
  const [loaded, setLoaded] = useState(false);
  const [paired, setPaired] = useState<Paired | null>(null);

  useEffect(() => {
    readPaired().then((p) => { setPaired(p); setLoaded(true); }, () => setLoaded(true));
  }, []);

  const unpair = async () => {
    await forgetPaired();
    setPaired(null);
  };

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: C.card }}>
      <StatusBar barStyle="dark-content" />
      {!loaded ? <View style={{ flex: 1, backgroundColor: C.canvas }} />
        : !paired ? <ScanScreen onPaired={async (p) => { await writePaired(p); setPaired(p); }} />
        : paired.expiresAt <= now() ? <RefusedScreen message="This phone's pairing with your PC ended after 90 days. Pair it again." unpair={unpair} />
        : <Paired paired={paired} unpair={unpair} />}
    </SafeAreaView>
  );
}

function Paired({ paired, unpair }: { paired: Paired; unpair: () => void }) {
  const pc = usePc(paired);
  const [tab, setTab] = useState<Tab>("Home");
  const [runId, setRunId] = useState<string | null>(null);
  const canRun = paired.grant === "monitor_and_run";
  if (pc.refused) return <RefusedScreen message={pc.refused} unpair={unpair} />;
  const go = (t: Tab) => { setRunId(null); setTab(t); };
  return (
    <View style={{ flex: 1 }}>
      <View style={{ flex: 1 }}>
        {runId ? <JobScreen pc={pc} id={runId} canRun={canRun} back={() => setRunId(null)} />
          : tab === "Home" ? <HomeScreen pc={pc} openRun={setRunId} openTab={go} />
          : tab === "Jobs" ? <JobsScreen pc={pc} openRun={setRunId} />
          : tab === "Run" ? <RunScreen pc={pc} canRun={canRun} />
          : <SettingsScreen pc={pc} paired={paired} unpair={unpair} />}
      </View>
      <Tabs on={runId ? "Jobs" : tab} go={go} />
    </View>
  );
}
