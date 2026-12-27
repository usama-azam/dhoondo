import { useRef, useState } from "react";
import { boxFromDrag } from "./photo.js";

const place = ([left, top, right, bottom]) => ({
  left: `${left * 100}%`,
  top: `${top * 100}%`,
  width: `${(right - left) * 100}%`,
  height: `${(bottom - top) * 100}%`,
});

/** The shopper's photo, with a box on each item found. Dragging draws a box of your own. */
export default function PhotoPanel({ url, items, active, customBox, detecting, onPick, onDraw }) {
  const frame = useRef(null);
  const start = useRef(null);
  const [draft, setDraft] = useState(null);

  const at = (event) => {
    const area = frame.current.getBoundingClientRect();
    return {
      x: (event.clientX - area.left) / area.width,
      y: (event.clientY - area.top) / area.height,
    };
  };

  const finish = (event) => {
    if (!start.current) return;
    const box = boxFromDrag(start.current, at(event));
    start.current = null;
    setDraft(null);
    if (box) onDraw(box);
  };

  const boxed = items.filter((item) => item.box);

  return (
    <div className="photo-panel">
      <div
        className="photo"
        ref={frame}
        onPointerDown={(event) => {
          if (event.target.closest("button")) return;
          event.currentTarget.setPointerCapture(event.pointerId);
          start.current = at(event);
        }}
        onPointerMove={(event) => {
          if (start.current) setDraft(boxFromDrag(start.current, at(event)));
        }}
        onPointerUp={finish}
        onPointerCancel={() => {
          start.current = null;
          setDraft(null);
        }}
      >
        <img src={url} alt="Your photo" draggable="false" />
        {!draft &&
          items.map(
            (item, index) =>
              item.box && (
                <button
                  key={index}
                  className="box"
                  style={place(item.box)}
                  aria-label={`Search for ${item.label}`}
                  aria-pressed={!customBox && index === active}
                  onClick={() => onPick(index)}
                />
              ),
          )}
        {(draft ?? customBox) && <div className="box custom" style={place(draft ?? customBox)} />}
        {detecting && <div className="scan" />}
      </div>

      {detecting ? (
        <p className="hint">Looking for clothes and shoes…</p>
      ) : (
        <>
          {boxed.length > 0 && (
            <div className="chips" role="group" aria-label="Items in your photo">
              {items.map((item, index) => (
                <button
                  key={index}
                  aria-pressed={!customBox && index === active}
                  onClick={() => onPick(index)}
                >
                  {item.label}
                </button>
              ))}
            </div>
          )}
          <p className="hint">
            {boxed.length > 0
              ? "Pick an item, or drag across the photo to choose your own area."
              : "Several things in the photo? Drag across the one you want."}
          </p>
        </>
      )}
    </div>
  );
}
