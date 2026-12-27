import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach, vi } from "vitest";

afterEach(cleanup);

// jsdom has no image decoding or object URLs.
URL.createObjectURL = () => "blob:photo";
URL.revokeObjectURL = () => {};
vi.mock("./photo.js", async (original) => ({
  ...(await original()),
  shrinkPhoto: vi.fn(async (file) => file),
}));
