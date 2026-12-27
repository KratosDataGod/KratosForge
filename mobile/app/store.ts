// This phone's pairing, kept in the platform's secure storage (Keychain or Android Keystore-backed).
// In the PoC the keys are software keys (ADR MC-ADR-003's PoC exception).
import * as SecureStore from "expo-secure-store";
import { loadPaired, savePaired, type Paired } from "../out/client.js";

const KEY = "kf.companion.paired.v1";

export async function readPaired(): Promise<Paired | null> {
  const text = await SecureStore.getItemAsync(KEY);
  if (!text) return null;
  try {
    return loadPaired(text);
  } catch {
    return null; // saved by another version: pair again
  }
}

export async function writePaired(p: Paired): Promise<void> {
  await SecureStore.setItemAsync(KEY, savePaired(p), { keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY });
}

export async function forgetPaired(): Promise<void> {
  await SecureStore.deleteItemAsync(KEY);
}
