import { useCallback, useEffect, useMemo, useState } from "react";
import { detectItems, getCatalogue, searchProducts } from "./api.js";
import Filters from "./Filters.jsx";
import { count } from "./format.js";
import { shrinkPhoto } from "./photo.js";
import PhotoInput from "./PhotoInput.jsx";
import PhotoPanel from "./PhotoPanel.jsx";
import Results from "./Results.jsx";

const NO_FILTERS = { text: "", group: "", gender: "", maxPrice: "", sort: "match", brand: "" };

export default function App() {
  const [catalogue, setCatalogue] = useState(null);
  const [photo, setPhoto] = useState(null);
  const [opening, setOpening] = useState(false);
  const [detecting, setDetecting] = useState(false);
  const [items, setItems] = useState([]);
  const [active, setActive] = useState(0);
  const [customBox, setCustomBox] = useState(null);
  const [filters, setFilters] = useState(NO_FILTERS);
  const [results, setResults] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    getCatalogue().then(setCatalogue, (problem) => setError(problem.message));
  }, []);

  useEffect(() => () => photo && URL.revokeObjectURL(photo.url), [photo]);

  const pickItem = useCallback((index, found) => {
    setActive(index);
    setCustomBox(null);
    const item = found[index];
    setFilters((now) => ({ ...now, group: item?.group ?? "", gender: item?.gender ?? "", brand: "" }));
  }, []);

  const openPhoto = useCallback(
    async (file) => {
      setError(null);
      setOpening(true);
      let blob;
      try {
        blob = await shrinkPhoto(file);
      } catch (problem) {
        setError(problem.message);
        return;
      } finally {
        setOpening(false);
      }
      setPhoto({ blob, url: URL.createObjectURL(blob) });
      setItems([]);
      setCustomBox(null);
      setFilters(NO_FILTERS);
      setResults(null);
      setDetecting(true);
      try {
        const found = await detectItems(blob);
        setItems(found.items);
        pickItem(0, found.items);
      } catch (problem) {
        // Finding items is a help, not a requirement: the whole photo can still be searched.
        console.warn("Item detection failed:", problem.message);
      } finally {
        setDetecting(false);
      }
    },
    [pickItem],
  );

  const reset = () => {
    setPhoto(null);
    setItems([]);
    setFilters(NO_FILTERS);
    setResults(null);
    setError(null);
  };

  const box = customBox ?? items[active]?.box ?? null;
  const searching = Boolean(photo || filters.text);
  const options = useMemo(
    () => ({
      text: filters.text,
      box,
      group: filters.group || null,
      gender: filters.gender || null,
      brands: filters.brand ? [filters.brand] : [],
      max_price: filters.maxPrice ? Number(filters.maxPrice) : null,
      sort: filters.sort,
    }),
    [filters, box],
  );

  useEffect(() => {
    if (!searching || detecting) return;
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    searchProducts(photo?.blob, options, controller.signal)
      .then((found) => {
        setResults(found);
        setLoading(false);
      })
      .catch((problem) => {
        if (problem.name === "AbortError") return;
        setError(problem.message);
        setLoading(false);
      });
    // A newer search cancels this one, so slow answers can't overwrite fresh ones.
    return () => controller.abort();
  }, [photo, options, searching, detecting]);

  return (
    <>
      <header className="top">
        <button className="logo" onClick={reset}>
          <img src="/favicon.svg" alt="" width="28" height="28" /> Dhoondo
        </button>
        {searching && (
          <button className="button" onClick={reset}>
            New search
          </button>
        )}
      </header>

      <main>
        {!searching ? (
          <>
            <PhotoInput
              busy={opening}
              onPhoto={openPhoto}
              onWords={(text) => setFilters({ ...NO_FILTERS, text })}
            />
            {error && (
              <p className="message error" role="alert">
                {error}
              </p>
            )}
          </>
        ) : (
          <div className={photo ? "layout" : "layout words-only"}>
            {photo && (
              <PhotoPanel
                url={photo.url}
                items={items}
                active={active}
                customBox={customBox}
                detecting={detecting}
                onPick={(index) => pickItem(index, items)}
                onDraw={(drawn) => {
                  setCustomBox(drawn);
                  setFilters((now) => ({ ...now, group: "", gender: "", brand: "" }));
                }}
              />
            )}
            <section aria-label="Similar products">
              <Filters
                filters={filters}
                groups={catalogue?.groups ?? {}}
                hasPhoto={Boolean(photo)}
                onChange={setFilters}
              />
              <Results
                results={results}
                loading={loading}
                error={error}
                brand={filters.brand}
                onBrand={(brand) => setFilters({ ...filters, brand })}
                photo={photo?.blob}
                box={box}
                canCompare={Boolean(photo && catalogue?.vlm)}
              />
            </section>
          </div>
        )}
      </main>

      <footer>
        {catalogue?.products > 0 && (
          <p>
            Searching {count(catalogue.products, "product", "products")} from{" "}
            {Object.values(catalogue.brands).map((brand) => brand.name).join(", ")}. Prices last
            checked {new Date(catalogue.updated_at).toLocaleDateString("en-PK", { dateStyle: "medium" })}.
          </p>
        )}
        <p>
          Your photo isn't saved.
          {catalogue?.vlm && " It's sent to an AI service to spot and compare items."} Dhoondo is
          a student project, not connected to these brands. You buy from their own websites.
        </p>
      </footer>
    </>
  );
}
