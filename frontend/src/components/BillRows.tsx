// The itemized bill. Rendered identically in the cart panel, the REST order
// preview and the chat confirm card, so the full bill always appears before any
// place-order action. Amounts use tabular figures; the currency is stated once
// under the bill rather than repeated next to every amount.

import { formatInr, type BillRow } from '../utils/money';

export function BillRows({ rows, currency }: { rows: BillRow[]; currency: string }) {
  return (
    <>
      <dl className="bill-rows">
        {rows.map((row) => (
          <div
            key={row.key}
            className={`bill-row ${row.emphasis ? 'bill-row-total' : ''}`.trim()}
          >
            <dt className="bill-label">{row.label}</dt>
            <dd key={row.valueInr} className="bill-value tnum bill-flash">
              {formatInr(row.valueInr)}
            </dd>
          </div>
        ))}
      </dl>
      <p className="hint">All amounts in {currency}.</p>
    </>
  );
}
