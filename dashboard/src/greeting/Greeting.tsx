import type { GreetingData } from "./types";
import "./greeting.css";
import { Sunrise, Sunset } from "lucide-react";
import { Icon } from "../ui/Icon";

export const clock = (iso: string) =>
  new Date(iso).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });

function SunIcon({ rising }: { rising: boolean }) {
  return (
    <Icon of={rising ? Sunrise : Sunset} size={20} />
  );
}

export function Greeting({ greeting }: { greeting: GreetingData }) {
  const town = greeting.place?.split(",")[0];
  const showTown = town && (greeting.temperature !== null || greeting.uv_index != null || greeting.sunrise);
  return (
    <header className="greeting">
      <p className="greeting-words">{greeting.words}</p>
      {(showTown || greeting.sunrise) && (
        <ul className="greeting-facts">
          {showTown && (
            <li>
              {town}
              {greeting.temperature !== null && <b>{greeting.temperature}°</b>}
            </li>
          )}
          {greeting.uv_index != null && (
            <li aria-label={`UV index ${greeting.uv_index}`}>UV <b>{greeting.uv_index}</b></li>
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
