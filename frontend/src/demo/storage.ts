import type { SavedHome } from "../home/home";
import { SAMPLE_HOME } from "./sample-home";

const STORAGE_KEY = "circadia-demo-home";

export function saveHome(home: SavedHome) {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(home));
  } catch (error) {
    console.info("Der Browser speichert nichts, Änderungen gelten bis zum Neuladen.", error);
  }
}

export function loadHome(): SavedHome {
  try {
    const home = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "null") as SavedHome | null;
    return home?.rooms.length ? home : SAMPLE_HOME;
  } catch {
    return SAMPLE_HOME;
  }
}

export const forgetHome = () => localStorage.removeItem(STORAGE_KEY);
