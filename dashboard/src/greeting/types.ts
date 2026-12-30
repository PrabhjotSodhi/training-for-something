/** The words above the plate, as GET /api/overview returns them. Times are UTC. */
export type GreetingData = {
  words: string;
  place: string | null;
  sunrise: string | null;
  sunset: string | null;
  temperature: number | null;
  uv_index?: number | null;
};

/** The person's name, town, birth year and sex, as GET and POST /api/profile carry them. */
export type Profile = {
  first_name: string | null;
  place: string | null;
  latitude: number | null;
  longitude: number | null;
  weather: boolean;
  birth_year: number | null;
  reference_sex: "female" | "male" | null;
};

/** One place Open-Meteo found for the typed town, with its rounded position. */
export type Town = { place: string; latitude: number; longitude: number };
