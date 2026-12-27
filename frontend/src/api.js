// Every call to the Python server goes through here.

async function send(path, body, signal) {
  let response;
  try {
    response = await fetch(path, { method: body ? "POST" : "GET", body, signal });
  } catch (error) {
    if (error.name === "AbortError") throw error;
    throw new Error("Can't reach the server. Check your connection and try again.");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = typeof data?.detail === "string" ? data.detail : null;
    throw new Error(detail ?? "Something went wrong on our side. Please try again.");
  }
  return data;
}

function form(fields) {
  const data = new FormData();
  for (const [name, value] of Object.entries(fields)) {
    if (value !== null && value !== undefined) data.append(name, value);
  }
  return data;
}

export const getCatalogue = () => send("/api/catalogue");

export const detectItems = (photo, signal) => send("/api/detect", form({ photo }), signal);

export const searchProducts = (photo, options, signal) =>
  send("/api/search", form({ photo, options: JSON.stringify(options) }), signal);

export const compareProduct = (photo, box, productId) =>
  send(
    "/api/compare",
    form({ photo, product_id: productId, options: JSON.stringify({ box }) }),
  );
