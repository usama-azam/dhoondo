import { useEffect, useRef, useState } from "react";

const EXAMPLES = ["black leather loafers", "olive green jacket", "white kurta", "chunky white sneakers"];

export default function PhotoInput({ onPhoto, onWords, busy }) {
  const [over, setOver] = useState(false);
  const [words, setWords] = useState("");
  const input = useRef(null);

  // Lets people paste a screenshot straight from Instagram or WhatsApp.
  useEffect(() => {
    const paste = (event) => {
      const file = [...(event.clipboardData?.files ?? [])].find((f) => f.type.startsWith("image/"));
      if (file) onPhoto(file);
    };
    window.addEventListener("paste", paste);
    return () => window.removeEventListener("paste", paste);
  }, [onPhoto]);

  const drop = (event) => {
    event.preventDefault();
    setOver(false);
    const file = event.dataTransfer.files[0];
    if (file) onPhoto(file);
  };

  return (
    <section className="start">
      <h1>Saw something you like? Find it, or find it cheaper.</h1>
      <p className="lead">
        Add a photo of shoes or menswear. We'll show the closest matches from Pakistani brands and
        what each one costs.
      </p>

      <div
        className={over ? "drop over" : "drop"}
        onDragOver={(event) => {
          event.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={drop}
      >
        <input
          ref={input}
          id="photo"
          type="file"
          accept="image/*"
          className="hidden"
          onChange={(event) => {
            const file = event.target.files[0];
            event.target.value = "";
            if (file) onPhoto(file);
          }}
        />
        <label htmlFor="photo" className="button primary" aria-disabled={busy}>
          {busy ? "Opening your photo…" : "Choose or take a photo"}
        </label>
        <p>You can also drop one here, or paste a screenshot.</p>
      </div>

      <form
        className="words"
        onSubmit={(event) => {
          event.preventDefault();
          if (words.trim()) onWords(words.trim());
        }}
      >
        <label htmlFor="words">No photo? Describe it</label>
        <div className="row">
          <input
            id="words"
            value={words}
            maxLength={120}
            placeholder="brown suede chelsea boots"
            onChange={(event) => setWords(event.target.value)}
          />
          <button className="button">Search</button>
        </div>
        <div className="examples">
          {EXAMPLES.map((example) => (
            <button type="button" key={example} onClick={() => onWords(example)}>
              {example}
            </button>
          ))}
        </div>
      </form>
    </section>
  );
}
