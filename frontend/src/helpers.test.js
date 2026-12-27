import { describe, expect, it } from "vitest";
import { count, discount, rupees, sizeRange } from "./format.js";
import { boxFromDrag } from "./photo.js";

describe("boxFromDrag", () => {
  it("works in any drag direction and stays inside the photo", () => {
    const box = [0.2, 0.3, 0.6, 1];
    expect(boxFromDrag({ x: 0.2, y: 0.3 }, { x: 0.6, y: 1.4 })).toEqual(box);
    expect(boxFromDrag({ x: 0.6, y: 1.4 }, { x: 0.2, y: 0.3 })).toEqual(box);
  });
  it("ignores a tap", () => {
    expect(boxFromDrag({ x: 0.5, y: 0.5 }, { x: 0.51, y: 0.52 })).toBeNull();
  });
});

describe("format", () => {
  it("writes prices, discounts, counts and sizes", () => {
    expect(rupees(12500)).toBe("Rs 12,500");
    expect(discount(3500, 5000)).toBe(30);
    expect(discount(3500, null)).toBe(0);
    expect(count(1, "brand", "brands")).toBe("1 brand");
    expect(sizeRange(["S", "M"])).toBe("S, M");
    expect(sizeRange(["39", "40", "41", "42", "43"])).toBe("39 to 43");
  });
});
