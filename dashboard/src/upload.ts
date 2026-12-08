import { getJson, postBody } from "./http";

/** One upload as GET /api/uploads/{id} returns it. */
export type Upload<Result> = {
  id: number;
  kind: string;
  state: "working" | "ready" | "failed" | "confirmed" | "discarded";
  result: Result | null;
  message: string | null;
};

const LONG_EDGE = 1600;
const POLL_MS = 2000;

/** Shrink a photo to 1600 px on its long edge as a JPEG. Drawing it again drops its location data. */
async function shrink(photo: File): Promise<Blob> {
  const bitmap = await createImageBitmap(photo).catch(() => {
    throw new Error("TFS could not open this photo. Try a JPEG or PNG.");
  });
  const scale = Math.min(1, LONG_EDGE / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  canvas.getContext("2d")!.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  return new Promise((resolve, reject) =>
    canvas.toBlob(
      (blob) => (blob ? resolve(blob) : reject(new Error("TFS could not read this photo."))),
      "image/jpeg",
      0.85,
    ),
  );
}

/** Send a photo, a PDF or typed text for the person's AI tool to read. PDFs go as they are. */
export async function sendUpload<Result>(kind: string, input: File | string): Promise<Upload<Result>> {
  const body =
    typeof input === "string"
      ? new Blob([JSON.stringify({ text: input })], { type: "application/json" })
      : input.type === "application/pdf"
        ? input
        : await shrink(input);
  return postBody(`/api/uploads?kind=${kind}`, body);
}

/** Check the upload every 2 seconds while it is working. Returns a function that stops checking. */
export function watchUpload<Result>(
  id: number,
  onChange: (upload: Upload<Result>) => void,
  onError: (error: Error) => void,
): () => void {
  let timer: ReturnType<typeof setTimeout>;
  let stopped = false;
  let misses = 0;
  const check = () =>
    getJson<Upload<Result>>(`/api/uploads/${id}`).then(
      (upload) => {
        if (stopped) return;
        misses = 0;
        onChange(upload);
        if (upload.state === "working") timer = setTimeout(check, POLL_MS);
      },
      (error: Error) => {
        if (stopped) return;
        // One dropped request should not end the read. Three in a row means TFS is gone.
        if (++misses < 3) timer = setTimeout(check, POLL_MS);
        else onError(error);
      },
    );
  timer = setTimeout(check, POLL_MS);
  return () => {
    stopped = true;
    clearTimeout(timer);
  };
}
