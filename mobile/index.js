// The Expo Go entry (MC-007 PoC). Random numbers first: the crypto code asks for them on import.
import "./app/polyfills";
import { registerRootComponent } from "expo";
import App from "./app/App";

registerRootComponent(App);
