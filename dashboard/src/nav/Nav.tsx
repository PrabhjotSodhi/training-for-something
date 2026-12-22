import { AddButton, AddRow } from "./Add";
import { CoachButton } from "./Coach";
import { TabIcon, tabs, type Tab } from "./tabs";
import "../ui/glass.css";
import "./nav.css";
import { ChevronLeft } from "lucide-react";
import { Icon } from "../ui/Icon";
import { useGlide } from "../ui/glide";
import { useLens } from "./lens";
import { RecapLink } from "../recap/2026/Recap2026";

type Props = { active?: Tab | "Settings"; coach: boolean };

/** Desktop, 900 px and up: Add, the four pages, then the coach and Settings at the bottom. */
export function Sidebar({ active, coach }: Props) {
  const pages = useGlide<HTMLElement>(tabs.findIndex((tab) => tab.name === active));
  return (
    <aside className="sidebar">
      <p className="sidebar-mark">Training For Something</p>
      <AddRow />
      <nav ref={pages} className="sidebar-nav" aria-label="Pages">
        <span className="glider" />
        {tabs.map((tab) => (
          <a key={tab.name} data-glide href={tab.hash} aria-current={tab.name === active ? "page" : undefined}>
            <TabIcon name={tab.name} size={20} />
            {tab.name}
          </a>
        ))}
      </nav>
      <nav className="sidebar-nav sidebar-foot" aria-label="Settings">
        {coach && <CoachButton row />}
        <RecapLink />
        <a href="#settings" aria-current={active === "Settings" ? "page" : undefined}>
          <TabIcon name="Settings" size={20} />
          Settings
        </a>
      </nav>
    </aside>
  );
}

/** Under 900 px: the four pages in a floating glass bar, and "+" beside it. */
export function TabBar({ active }: { active?: Tab | "Settings" }) {
  const pages = useLens(tabs.findIndex((tab) => tab.name === active));
  return (
    <div className="tab-dock">
      <nav ref={pages} className="tab-bar glass" aria-label="Pages">
        <span className="lens-glow" />
        <span className="lens"><i /><i /></span>
        {tabs.map((tab) => (
          <a key={tab.name} href={tab.hash} aria-current={tab.name === active ? "page" : undefined}>
            <TabIcon name={tab.name} />
            {tab.name}
          </a>
        ))}
      </nav>
      <AddButton />
    </div>
  );
}

/** The coach and Settings in one glass capsule. Settings leaves it while Settings is open. */
function Capsule({ coach, settings = true }: { coach: boolean; settings?: boolean }) {
  if (!coach && !settings) return null;
  return (
    <div className="head-capsule glass">
      {coach && <CoachButton />}
      {settings && (
        <a className="round-button" href="#settings" aria-label="Settings">
          <TabIcon name="Settings" size={20} />
        </a>
      )}
    </div>
  );
}

/** Under 900 px each page opens with its name, then the capsule. */
export function PageHead({ title, coach }: { title: string; coach: boolean }) {
  return (
    <header className="page-head">
      <h1>{title}</h1>
      <Capsule coach={coach} />
    </header>
  );
}

/** A pushed page's top row: a round glass back button, and the capsule under 900 px. The page sets its own title. */
export function PushedHead({ back, coach, settings }: { back: { hash: string; label: string }; coach: boolean; settings: boolean }) {
  return (
    <header className="pushed-head">
      <a className="round-button glass" href={back.hash} aria-label={`Back to ${back.label}`}>
        <Icon of={ChevronLeft} size={20} />
      </a>
      <Capsule coach={coach} settings={settings} />
    </header>
  );
}
