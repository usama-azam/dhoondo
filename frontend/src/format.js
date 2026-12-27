const number = new Intl.NumberFormat("en-PK");

export const rupees = (amount) => `Rs ${number.format(amount)}`;

export const count = (amount, one, many) =>
  `${number.format(amount)} ${amount === 1 ? one : many}`;

export function discount(price, oldPrice) {
  return oldPrice ? Math.round((1 - price / oldPrice) * 100) : 0;
}

export function sizeRange(sizes) {
  if (sizes.length === 0) return "";
  if (sizes.length <= 4) return sizes.join(", ");
  return `${sizes[0]} to ${sizes[sizes.length - 1]}`;
}
