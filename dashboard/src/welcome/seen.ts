import { getJson, postJson } from "../http";
import { newest } from "../whats-new/releases";
import type { Profile } from "../greeting/types";

const KEY = "tfs-welcome-seen";

/** Remember on this device that the welcome has been shown, so it never opens again by itself.
    A new install starts with this release's notes read, on every device. */
export function markSeen() {
  localStorage.setItem(KEY, "1");
  postJson("/api/profile/whats-new", { version: newest }).catch(() => undefined);
}

/** The welcome opens once, while no goal and no first name are saved. */
export async function needsWelcome(): Promise<boolean> {
  if (localStorage.getItem(KEY)) return false;
  const profile = await getJson<Profile>("/api/profile").catch(() => undefined);
  return !!profile && !profile.first_name;
}
