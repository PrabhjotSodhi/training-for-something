import { getJson } from "../http";
import type { Profile } from "../greeting/types";

const KEY = "tfs-welcome-seen";

/** Remember on this device that the welcome has been shown, so it never opens again by itself. */
export const markSeen = () => localStorage.setItem(KEY, "1");

/** The welcome opens once, while no goal and no first name are saved. */
export async function needsWelcome(): Promise<boolean> {
  if (localStorage.getItem(KEY)) return false;
  const profile = await getJson<Profile>("/api/profile").catch(() => undefined);
  return !!profile && !profile.first_name;
}
