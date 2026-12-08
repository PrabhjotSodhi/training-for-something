import { Cards } from "./Cards";
import { useOverview } from "./useOverview";

export function Training() {
  return <Cards page="training" {...useOverview()} />;
}
