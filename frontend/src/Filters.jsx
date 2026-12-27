import { useEffect, useState } from "react";

/** Waits for a pause in typing, so each keystroke doesn't start a search. */
function DelayedInput({ value, onCommit, ...rest }) {
  const [draft, setDraft] = useState(value);
  useEffect(() => setDraft(value), [value]);
  useEffect(() => {
    if (draft === value) return;
    const timer = setTimeout(() => onCommit(draft), 500);
    return () => clearTimeout(timer);
  }, [draft, value, onCommit]);
  return <input {...rest} value={draft} onChange={(event) => setDraft(event.target.value)} />;
}

export default function Filters({ filters, groups, hasPhoto, onChange }) {
  const set = (name) => (value) => onChange({ ...filters, [name]: value });
  const pick = (name) => (event) => set(name)(event.target.value);

  return (
    <div className="filters">
      <div className="field wide">
        <label htmlFor="text">{hasPhoto ? "Change something" : "Looking for"}</label>
        <DelayedInput
          id="text"
          value={filters.text}
          maxLength={120}
          placeholder={hasPhoto ? "same but in brown" : "brown suede chelsea boots"}
          onCommit={set("text")}
        />
      </div>
      <div className="field">
        <label htmlFor="group">Type</label>
        <select id="group" value={filters.group} onChange={pick("group")}>
          <option value="">Everything</option>
          {Object.entries(groups).map(([key, label]) => (
            <option key={key} value={key}>
              {label}
            </option>
          ))}
        </select>
      </div>
      <div className="field">
        <label htmlFor="gender">For</label>
        <select id="gender" value={filters.gender} onChange={pick("gender")}>
          <option value="">Anyone</option>
          <option value="men">Men</option>
          <option value="women">Women</option>
        </select>
      </div>
      <div className="field">
        <label htmlFor="max">Up to</label>
        <DelayedInput
          id="max"
          inputMode="numeric"
          value={filters.maxPrice}
          placeholder="Rs"
          onCommit={(value) => set("maxPrice")(value.replace(/\D/g, ""))}
        />
      </div>
      <div className="field">
        <label htmlFor="sort">Order</label>
        <select id="sort" value={filters.sort} onChange={pick("sort")}>
          <option value="match">Best match</option>
          <option value="price_low">Lowest price</option>
          <option value="price_high">Highest price</option>
        </select>
      </div>
    </div>
  );
}
