/** When a JPEG was taken, from its EXIF DateTimeOriginal, as a datetime-local value. Null when it has none.
 * Read before the photo is shrunk, because redrawing it drops the EXIF block with its location. */
export async function takenAt(photo: Blob): Promise<string | null> {
  const view = new DataView(await photo.slice(0, 128 * 1024).arrayBuffer());
  if (view.byteLength < 4 || view.getUint16(0) !== 0xffd8) return null;
  for (let at = 2; at + 10 <= view.byteLength; at += 2 + view.getUint16(at + 2)) {
    const marker = view.getUint16(at);
    if (marker === 0xffe1 && view.getUint32(at + 4) === 0x45786966) return exifTime(view, at + 10);
    if (marker >> 8 !== 0xff || marker === 0xffda) return null;
  }
  return null;
}

function exifTime(view: DataView, tiff: number): string | null {
  const little = view.getUint16(tiff) === 0x4949;
  const find = (ifd: number, tag: number) => {
    for (let entry = ifd + 2; entry < ifd + 2 + view.getUint16(ifd, little) * 12; entry += 12) {
      if (view.getUint16(entry, little) === tag) return view.getUint32(entry + 8, little);
    }
    return null;
  };
  // A broken EXIF block reads past the bytes held and throws. The photo then simply has no time.
  try {
    const exif = find(tiff + view.getUint32(tiff + 4, little), 0x8769);
    const offset = exif === null ? null : find(tiff + exif, 0x9003);
    if (offset === null) return null;
    const text = String.fromCharCode(...new Uint8Array(view.buffer, tiff + offset, 16));
    const match = /^(\d{4}):(\d\d):(\d\d) (\d\d):(\d\d)$/.exec(text);
    return match ? `${match[1]}-${match[2]}-${match[3]}T${match[4]}:${match[5]}` : null;
  } catch {
    return null;
  }
}
