import type { ComponentType } from "react";
import { Overview } from "./Overview";
import { Settings } from "./Settings";

/** A page opened on top of another has a back button, no gear, and closes with Escape. */
type Route = { page: ComponentType; pushed?: boolean };

/** Every page by its location hash. Any other hash opens the Overview. */
export const routes: Record<string, Route> = {
  "": { page: Overview },
  "#settings": { page: Settings, pushed: true },
};
