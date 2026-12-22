// Money and bill math. All amounts are integer INR, formatted with the rupee sign
// and tabular figures. The bill always shows item rows, the item total, the
// delivery fee when it is non-zero, and the total, before any place-order action.

export function formatInr(amountInr: number): string {
  return (
    '₹' +
    new Intl.NumberFormat('en-IN', { maximumFractionDigits: 0 }).format(amountInr)
  );
}

export interface PricedLine {
  dish_id: string;
  name: string;
  quantity: number;
  unit_price_inr: number;
  line_total_inr: number;
}

export function lineTotalInr(unitPriceInr: number, quantity: number): number {
  return unitPriceInr * quantity;
}

export function subtotalInr(lines: ReadonlyArray<{ line_total_inr: number }>): number {
  return lines.reduce((sum, line) => sum + line.line_total_inr, 0);
}

export function totalInr(subtotal: number, deliveryFeeInr: number): number {
  return subtotal + deliveryFeeInr;
}

export interface BillRow {
  key: string;
  label: string;
  valueInr: number;
  emphasis: boolean;
}

export interface BillSource {
  items: ReadonlyArray<PricedLine>;
  subtotal_inr: number;
  delivery_fee_inr: number;
  total_inr: number;
}

// Rows are ordered the way the bill is read: lines, item total, fee, grand total.
// A zero delivery fee row is omitted so the bill stays honest and short.
export function billRows(view: BillSource): BillRow[] {
  const rows: BillRow[] = view.items.map((line) => ({
    key: `item-${line.dish_id}`,
    label: `${line.name} x ${line.quantity}`,
    valueInr: line.line_total_inr,
    emphasis: false,
  }));
  rows.push({
    key: 'subtotal',
    label: 'Item total',
    valueInr: view.subtotal_inr,
    emphasis: false,
  });
  if (view.delivery_fee_inr > 0) {
    rows.push({
      key: 'delivery',
      label: 'Delivery fee',
      valueInr: view.delivery_fee_inr,
      emphasis: false,
    });
  }
  rows.push({ key: 'total', label: 'Total', valueInr: view.total_inr, emphasis: true });
  return rows;
}

// Cross-checks a bill view against its own lines, so a rendering bug cannot
// silently show a total that disagrees with the item rows.
export function billIsConsistent(view: BillSource): boolean {
  return (
    subtotalInr(view.items) === view.subtotal_inr &&
    totalInr(view.subtotal_inr, view.delivery_fee_inr) === view.total_inr &&
    view.items.every(
      (line) => line.line_total_inr === lineTotalInr(line.unit_price_inr, line.quantity),
    )
  );
}
