// Hermes has no Web Crypto. The keys and Noise need crypto.getRandomValues: expo-crypto's comes
// from the platform's secure random source.
import { getRandomValues } from "expo-crypto";

const g = globalThis as unknown as { crypto?: { getRandomValues?: unknown } };
if (!g.crypto) g.crypto = {};
if (typeof g.crypto.getRandomValues !== "function") g.crypto.getRandomValues = getRandomValues;
