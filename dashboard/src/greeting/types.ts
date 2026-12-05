/** The words above the plate, as GET /api/overview returns them. Times are UTC. */
export type GreetingData = {
  words: string;
  place: string | null;
  sunrise: string | null;
  sunset: string | null;
  temperature: number | null;
};
