import { useState } from "react";
import { compareProduct } from "./api.js";
import { count, discount, rupees, sizeRange } from "./format.js";

/** The price comparison: each brand's cheapest similar product. Pressing one filters to it. */
function BrandPrices({ brands, chosen, onChoose }) {
  if (brands.length < 2 && !chosen) return null;
  return (
    <div className="brands" role="group" aria-label="Lowest similar price by brand">
      {brands.map((row) => (
        <button
          key={row.brand}
          aria-pressed={chosen === row.brand}
          onClick={() => onChoose(chosen === row.brand ? "" : row.brand)}
        >
          <span>{row.name}</span>{" "}
          <strong>from {rupees(row.from_price)}</strong>
        </button>
      ))}
    </div>
  );
}

function Compare({ photo, box, product }) {
  const [state, setState] = useState({ status: "idle" });
  const run = async () => {
    setState({ status: "loading" });
    try {
      setState({ status: "done", ...(await compareProduct(photo, box, product.product_id)) });
    } catch (error) {
      setState({ status: "failed", message: error.message });
    }
  };
  if (state.status === "done") {
    return (
      <div className="compare">
        {state.same.length > 0 && <p><b>Same:</b> {state.same.join(", ")}</p>}
        {state.different.length > 0 && <p><b>Different:</b> {state.different.join(", ")}</p>}
      </div>
    );
  }
  return (
    <>
      <button className="link" onClick={run} disabled={state.status === "loading"}>
        {state.status === "loading" ? "Comparing…" : "What's different?"}
      </button>
      {state.status === "failed" && <p className="small error">{state.message}</p>}
    </>
  );
}

function ProductCard({ product, photo, box, canCompare }) {
  const off = discount(product.price, product.old_price);
  return (
    <li className="card">
      <a href={product.url} target="_blank" rel="noopener noreferrer">
        <div className="picture">
          <img
            src={product.image}
            alt=""
            loading="lazy"
            referrerPolicy="no-referrer"
            onLoad={({ target }) =>
              target.classList.toggle("tall", target.naturalHeight > target.naturalWidth * 1.2)
            }
          />
          {off > 0 && <span className="off">{off}% off</span>}
        </div>
        <p className="brand">{product.brand_name}</p>
        <h3>{product.title}</h3>
        <p className="price">
          {rupees(product.price)} {off > 0 && <s>{rupees(product.old_price)}</s>}
        </p>
        {product.sizes.length > 0 && <p className="small">Sizes {sizeRange(product.sizes)}</p>}
        <span className="go">View at {product.brand_name}</span>
      </a>
      {canCompare && <Compare photo={photo} box={box} product={product} />}
    </li>
  );
}

export default function Results({ results, loading, error, brand, onBrand, photo, box, canCompare }) {
  if (error) {
    return (
      <p className="message error" role="alert">
        {error}
      </p>
    );
  }
  if (!results) {
    return (
      <ul className="grid" aria-label="Loading products">
        {Array.from({ length: 8 }, (_, index) => (
          <li key={index} className="card skeleton" />
        ))}
      </ul>
    );
  }
  const { products, brands, confident } = results;
  return (
    <div className={loading ? "results busy" : "results"} aria-busy={loading}>
      <p className="count" role="status">
        {products.length === 0
          ? "Nothing matches those choices."
          : confident
            ? `${count(products.length, "similar product", "similar products")} from ${count(brands.length, "brand", "brands")}`
            : "Nothing very close. These are the nearest we have."}
      </p>
      {products.length === 0 && (
        <p className="message">Try a higher price, a different type, or remove the brand.</p>
      )}
      <BrandPrices brands={brands} chosen={brand} onChoose={onBrand} />
      <ul className="grid">
        {products.map((product) => (
          <ProductCard
            key={product.product_id}
            product={product}
            photo={photo}
            box={box}
            canCompare={canCompare}
          />
        ))}
      </ul>
    </div>
  );
}
