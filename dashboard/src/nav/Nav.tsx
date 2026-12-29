import type { MouseEvent } from "react";
import { AddButton, AddRow } from "./Add";
import { CoachButton } from "./Coach";
import { TabIcon, tabs, type Tab } from "./tabs";
import "../ui/glass.css";
import "./nav.css";
import { ChevronLeft } from "lucide-react";
import { Icon } from "../ui/Icon";
import { useGlide } from "../ui/glide";
import { useLargeTitle } from "./largeTitle";
import { useLens } from "./lens";
import { RecapLink } from "../recap/2026/Recap2026";
import { pageOf, type Back } from "../routes";
import { calm } from "../ui/spring";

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

/** A tap on the open page's own tab goes back to its top. */
function toTop(event: MouseEvent<HTMLAnchorElement>) {
  if (pageOf(location.hash) !== event.currentTarget.hash) return;
  event.preventDefault();
  scrollTo({ top: 0, behavior: calm() ? "instant" : "smooth" });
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
          <a key={tab.name} href={tab.hash} aria-current={tab.name === active ? "page" : undefined} onClick={toTop}>
            <TabIcon name={tab.name} />
            {tab.name}
          </a>
        ))}
      </nav>
      <AddButton />
    </div>
  );
}

/** Under 900 px the top row stays while pages move under it: back on a pushed page, the page's name once its large title
    has scrolled away, then the coach and Settings in one glass capsule. Settings leaves the capsule while Settings is open. */
export function TopBar({ page, back, coach, onCoach, settings }: { page: string; back?: Back; coach: boolean; onCoach?: () => void; settings: boolean }) {
  const { bar, name, gone } = useLargeTitle(page);
  return (
    <header ref={bar} className="top-bar" data-titled={gone || undefined}>
      <span className="top-bar-back">{back && <BackButton back={back} />}</span>
      <span className="top-bar-title" aria-hidden="true">{name}</span>
      <span className="top-bar-end">
        {(coach || settings) && (
          <span className="head-capsule glass">
            {coach && <CoachButton onOpen={onCoach} />}
            {settings && (
              <a className="round-button" href="#settings" aria-label="Settings">
                <TabIcon name="Settings" size={20} />
              </a>
            )}
          </span>
        )}
      </span>
    </header>
  );
}

function BackButton({ back }: { back: Back }) {
  return (
    <a className="round-button glass" href={back.hash} aria-label={`Back to ${back.label}`}>
      <Icon of={ChevronLeft} size={20} />
    </a>
  );
}

/** Under 900 px a tab's page opens with its name, level with the top bar's buttons. */
export function PageHead({ title }: { title: string }) {
  return <header className="page-head"><h1>{title}</h1></header>;
}

/** The back button above a pushed page's own title. Under 900 px it only keeps the space the top bar floats over. */
export function PushedHead({ back }: { back: Back }) {
  return <header className="pushed-head"><BackButton back={back} /></header>;
}
