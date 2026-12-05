import type { GreetingData } from "./types";
import "./greeting.css";

const clock = (iso: string) =>
  new Date(iso).toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });

function SunIcon({ rising }: { rising: boolean }) {
  return (
    <svg viewBox="0 0 20 20" width="18" height="18" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" aria-hidden="true">
      <path d="M5.5 14a4.5 4.5 0 0 1 9 0M2.5 14h15M4 17h12" />
      <path d={rising ? "M10 3v4.5M7.8 5.2 10 3l2.2 2.2" : "M10 3v4.5M7.8 5.3 10 7.5l2.2-2.2"} />
    </svg>
  );
}

export function Greeting({ greeting }: { greeting: GreetingData }) {
  const town = greeting.place?.split(",")[0];
  const showTown = town && (greeting.temperature !== null || greeting.sunrise);
  return (
    <header className="greeting">
      <h1 className="greeting-words">{greeting.words}</h1>
      {(showTown || greeting.sunrise) && (
        <ul className="greeting-facts">
          {showTown && (
            <li>
              {town}
              {greeting.temperature !== null && <b>{greeting.temperature}°</b>}
            </li>
          )}
          {greeting.sunrise && greeting.sunset && (
            <>
              <li aria-label={`Sunrise ${clock(greeting.sunrise)}`}>
                <SunIcon rising />
                {clock(greeting.sunrise)}
              </li>
              <li aria-label={`Sunset ${clock(greeting.sunset)}`}>
                <SunIcon rising={false} />
                {clock(greeting.sunset)}
              </li>
            </>
          )}
        </ul>
      )}
    </header>
  );
}
