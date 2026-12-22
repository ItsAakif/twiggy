import { describe, expect, it } from 'vitest';
import {
  billIsConsistent,
  billRows,
  formatInr,
  lineTotalInr,
  subtotalInr,
  totalInr,
  type BillSource,
} from './money';

function sampleBill(): BillSource {
  return {
    items: [
      {
        dish_id: 'D0001',
        name: 'Mysore Masala Dosa',
        quantity: 2,
        unit_price_inr: 343,
        line_total_inr: 686,
      },
      {
        dish_id: 'D0010',
        name: 'Lemon Rice (Regular)',
        quantity: 1,
        unit_price_inr: 228,
        line_total_inr: 228,
      },
    ],
    subtotal_inr: 914,
    delivery_fee_inr: 0,
    total_inr: 914,
  };
}

describe('formatInr', () => {
  it('formats whole rupees with the rupee sign and no decimals', () => {
    expect(formatInr(189)).toBe('₹189');
    expect(formatInr(0)).toBe('₹0');
  });

  it('groups thousands the Indian way', () => {
    expect(formatInr(2140)).toBe('₹2,140');
    expect(formatInr(123456)).toBe('₹1,23,456');
  });
});

describe('bill math', () => {
  it('computes a line total as unit price times quantity', () => {
    expect(lineTotalInr(343, 2)).toBe(686);
    expect(lineTotalInr(343, 1)).toBe(343);
  });

  it('sums line totals into the subtotal', () => {
    const bill = sampleBill();
    expect(subtotalInr(bill.items)).toBe(914);
  });

  it('adds the delivery fee to the subtotal for the total', () => {
    expect(totalInr(914, 0)).toBe(914);
    expect(totalInr(914, 49)).toBe(963);
  });

  it('recomputes correctly after a quantity edit', () => {
    const bill = sampleBill();
    const edited = {
      ...bill,
      items: bill.items.map((line) =>
        line.dish_id === 'D0001'
          ? { ...line, quantity: 3, line_total_inr: lineTotalInr(line.unit_price_inr, 3) }
          : line,
      ),
    };
    const subtotal = subtotalInr(edited.items);
    expect(subtotal).toBe(1257);
    expect(totalInr(subtotal, edited.delivery_fee_inr)).toBe(1257);
  });

  it('accepts a consistent bill and rejects a drifted one', () => {
    expect(billIsConsistent(sampleBill())).toBe(true);
    const drifted = { ...sampleBill(), total_inr: 999 };
    expect(billIsConsistent(drifted)).toBe(false);
    const badLine = sampleBill();
    const driftedItems = badLine.items.map((line, index) =>
      index === 0 ? { ...line, line_total_inr: 1 } : line,
    );
    expect(billIsConsistent({ ...badLine, items: driftedItems })).toBe(false);
  });
});

describe('billRows', () => {
  it('lists item rows, the item total and the total, omitting a zero fee', () => {
    const rows = billRows(sampleBill());
    expect(rows.map((row) => row.label)).toEqual([
      'Mysore Masala Dosa x 2',
      'Lemon Rice (Regular) x 1',
      'Item total',
      'Total',
    ]);
    expect(rows[rows.length - 1]).toMatchObject({ valueInr: 914, emphasis: true });
  });

  it('includes the delivery fee row when the fee is non-zero', () => {
    const rows = billRows({ ...sampleBill(), delivery_fee_inr: 49, total_inr: 963 });
    expect(rows.map((row) => row.label)).toContain('Delivery fee');
    expect(rows[rows.length - 1].valueInr).toBe(963);
  });
});
