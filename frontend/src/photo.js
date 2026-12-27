const LONGEST_SIDE = 1280;

/** Shrinks a photo in the browser, so uploads stay quick on mobile data. */
export async function shrinkPhoto(file) {
  let bitmap;
  try {
    bitmap = await createImageBitmap(file, { imageOrientation: "from-image" });
  } catch {
    throw new Error("This browser can't open that file. Try a JPG or PNG photo.");
  }
  const scale = Math.min(1, LONGEST_SIDE / Math.max(bitmap.width, bitmap.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.round(bitmap.width * scale);
  canvas.height = Math.round(bitmap.height * scale);
  const context = canvas.getContext("2d");
  context.fillStyle = "#fff";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
  bitmap.close();
  return new Promise((resolve, reject) => {
    canvas.toBlob(
      (blob) => (blob ? resolve(blob) : reject(new Error("That photo couldn't be read."))),
      "image/jpeg",
      0.88,
    );
  });
}

/** Turns two corners of a drag into a box of fractions: [left, top, right, bottom]. */
export function boxFromDrag(start, end) {
  const clamp = (value) => Math.min(1, Math.max(0, value));
  const [x1, x2] = [clamp(start.x), clamp(end.x)].sort((a, b) => a - b);
  const [y1, y2] = [clamp(start.y), clamp(end.y)].sort((a, b) => a - b);
  return x2 - x1 > 0.05 && y2 - y1 > 0.05 ? [x1, y1, x2, y2] : null;
}
