import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, expect, it, vi } from "vitest";
import App from "./App.jsx";

const CATALOGUE = {
  products: 1500,
  brands: { ndure: { name: "Ndure", products: 900 }, furor: { name: "Furor", products: 600 } },
  updated_at: "2026-12-27T10:00:00+00:00",
  vlm: true,
  groups: { footwear: "Shoes", outerwear: "Jackets, sweaters" },
};
const ITEMS = [
  { label: "olive bomber jacket", category: "jacket", group: "outerwear", gender: "men", box: [0.1, 0.1, 0.9, 0.5] },
  { label: "white sneakers", category: "sneakers", group: "footwear", gender: null, box: [0.3, 0.8, 0.7, 1] },
];
const product = (id, brand, price) => ({
  product_id: id, brand: brand.toLowerCase(), brand_name: brand, title: `Product ${id}`, price,
  old_price: price * 2, sizes: ["40", "41"], url: `https://shop.example/${id}`, image: "https://x/i.jpg", score: 0.9,
});
const FOUND = {
  confident: true,
  brands: [
    { brand: "ndure", name: "Ndure", count: 1, from_price: 3999 },
    { brand: "furor", name: "Furor", count: 1, from_price: 5499 },
  ],
  products: [product(1, "Ndure", 3999), product(2, "Furor", 5499)],
};

let answers;
let searches;

beforeEach(() => {
  searches = [];
  answers = {
    "/api/catalogue": () => CATALOGUE,
    "/api/detect": () => ({ source: "vlm", items: ITEMS }),
    "/api/search": () => FOUND,
    "/api/compare": () => ({ same: ["colour"], different: ["no hood"], verdict: "similar" }),
  };
  vi.stubGlobal("fetch", async (path, { body }) => {
    if (path === "/api/search") {
      searches.push({ ...JSON.parse(body.get("options")), photo: Boolean(body.get("photo")) });
    }
    const answer = answers[path]();
    return answer instanceof Response ? answer : Response.json(answer);
  });
});

const failure = (status, detail) => () => Response.json({ detail }, { status });
const last = () => searches[searches.length - 1];

async function addPhoto(user) {
  render(<App />);
  await user.upload(screen.getByLabelText("Choose or take a photo"), new File(["x"], "me.jpg", { type: "image/jpeg" }));
}

it("searches for the first item found in a photo", async () => {
  await addPhoto(userEvent.setup());
  expect(await screen.findByText("2 similar products from 2 brands")).toBeInTheDocument();
  expect(last()).toMatchObject({ photo: true, group: "outerwear", gender: "men", box: ITEMS[0].box });
  const link = screen.getByRole("link", { name: /Product 1/ });
  expect(link).toHaveAttribute("href", "https://shop.example/1");
  expect(within(link).getByText("Rs 3,999")).toBeInTheDocument();
});

it("switches to another item in the photo", async () => {
  const user = userEvent.setup();
  await addPhoto(user);
  await user.click(await screen.findByRole("button", { name: "white sneakers" }));
  await waitFor(() => expect(last()).toMatchObject({ group: "footwear", gender: null, box: ITEMS[1].box }));
});

it("still searches the whole photo when finding items fails", async () => {
  vi.spyOn(console, "warn").mockImplementation(() => {});
  answers["/api/detect"] = failure(500, "broken");
  await addPhoto(userEvent.setup());
  expect(await screen.findByText(/2 similar products/)).toBeInTheDocument();
  expect(last()).toMatchObject({ photo: true, box: null, group: null });
});

it("searches by words, then filters and sorts", async () => {
  const user = userEvent.setup();
  render(<App />);
  await user.click(screen.getByRole("button", { name: "white kurta" }));
  await screen.findByText(/2 similar products/);
  expect(last()).toMatchObject({ photo: false, text: "white kurta" });

  await user.selectOptions(screen.getByLabelText("Order"), "price_low");
  await user.click(screen.getByRole("button", { name: /Ndure from Rs 3,999/ }));
  fireEvent.change(screen.getByLabelText("Up to"), { target: { value: "Rs 6,000" } });
  await waitFor(() =>
    expect(last()).toMatchObject({ sort: "price_low", brands: ["ndure"], max_price: 6000 }),
  );
});

it("says so when nothing is close", async () => {
  answers["/api/search"] = () => ({ ...FOUND, confident: false });
  await addPhoto(userEvent.setup());
  expect(await screen.findByText(/Nothing very close/)).toBeInTheDocument();
});

it("shows the server's own message when a search is refused", async () => {
  answers["/api/search"] = failure(429, "Too many searches in a short time. Please wait a minute.");
  await addPhoto(userEvent.setup());
  expect(await screen.findByRole("alert")).toHaveTextContent("Please wait a minute");
});

it("explains the difference between the photo and a product", async () => {
  const user = userEvent.setup();
  await addPhoto(user);
  const [button] = await screen.findAllByRole("button", { name: "What's different?" });
  await user.click(button);
  expect(await screen.findByText(/no hood/)).toBeInTheDocument();
});
