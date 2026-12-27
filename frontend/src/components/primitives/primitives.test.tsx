// Contract tests for the redesign primitives. Each primitive renders to static
// markup and is asserted on tag, role, and variant class markers so the page
// slices can rely on stable hooks. Markers reference tokens.css variables.

import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import {
  Badge,
  Button,
  Card,
  Chip,
  Input,
  Select,
  Skeleton,
  Spinner,
} from './index';
import { cn } from './utils';

describe('cn', () => {
  it('joins inputs and resolves tailwind conflicts', () => {
    expect(cn('px-2', 'px-4')).toBe('px-4');
    expect(cn('a', undefined, false, 'b')).toBe('a b');
  });
});

describe('Button', () => {
  it('renders a native button, type button by default', () => {
    const html = renderToStaticMarkup(<Button>Save</Button>);
    expect(html).toContain('<button');
    expect(html).toContain('type="button"');
    expect(html).toContain('Save');
  });

  it('primary uses the brand orange action fill with on-action ink text', () => {
    const html = renderToStaticMarkup(<Button variant="primary">Pay</Button>);
    expect(html).toContain('bg-[var(--color-action)]');
    expect(html).toContain('text-[var(--color-on-action)]');
  });

  it('secondary uses a surface fill with a control border', () => {
    const html = renderToStaticMarkup(<Button variant="secondary">Back</Button>);
    expect(html).toContain('bg-[var(--surface)]');
    expect(html).toContain('border-[var(--color-border-control)]');
    expect(html).toContain('text-[var(--text)]');
  });

  it('ghost is transparent with strong brand text', () => {
    const html = renderToStaticMarkup(<Button variant="ghost">Skip</Button>);
    expect(html).toContain('bg-transparent');
    expect(html).toContain('text-[var(--brand-strong)]');
  });

  it('sizes keep the 44px minimum target', () => {
    const sm = renderToStaticMarkup(<Button size="sm">A</Button>);
    const md = renderToStaticMarkup(<Button size="md">A</Button>);
    const lg = renderToStaticMarkup(<Button size="lg">A</Button>);
    expect(sm).toContain('min-h-11');
    expect(md).toContain('min-h-11');
    expect(lg).toContain('min-h-12');
    expect(sm).toContain('px-3');
    expect(md).toContain('px-4');
    expect(lg).toContain('px-6');
  });

  it('shows a visible focus outline', () => {
    const html = renderToStaticMarkup(<Button>A</Button>);
    expect(html).toContain('focus-visible:outline-2');
  });

  it('passes native attributes through', () => {
    const html = renderToStaticMarkup(
      <Button disabled aria-label="Close">
        X
      </Button>,
    );
    expect(html).toContain('disabled=""');
    expect(html).toContain('aria-label="Close"');
  });
});

describe('Card', () => {
  it('renders a rounded surface with the card shadow', () => {
    const html = renderToStaticMarkup(<Card>Body</Card>);
    expect(html).toContain('<div');
    expect(html).toContain('rounded-[var(--radius-card)]');
    expect(html).toContain('bg-[var(--surface)]');
    expect(html).toContain('shadow-[var(--shadow-card)]');
  });

  it('lifts on hover only when interactive', () => {
    const plain = renderToStaticMarkup(<Card>Body</Card>);
    const lift = renderToStaticMarkup(<Card interactive>Body</Card>);
    expect(plain).not.toContain('hover:-translate-y-1');
    expect(lift).toContain('hover:-translate-y-1');
  });

  it('accepts className overrides', () => {
    const html = renderToStaticMarkup(<Card className="p-4">Body</Card>);
    expect(html).toContain('p-4');
  });
});

describe('Input', () => {
  it('links label and input through htmlFor and id', () => {
    const html = renderToStaticMarkup(<Input label="Email" id="email" />);
    expect(html).toContain('<label');
    expect(html).toContain('for="email"');
    expect(html).toContain('id="email"');
    expect(html).toContain('Email');
  });

  it('renders no label element when the label is omitted', () => {
    const html = renderToStaticMarkup(<Input id="q" />);
    expect(html).not.toContain('<label');
    expect(html).toContain('<input');
  });

  it('keeps the 44px target and the control border', () => {
    const html = renderToStaticMarkup(<Input id="q" />);
    expect(html).toContain('min-h-11');
    expect(html).toContain('border-[var(--color-border-control)]');
  });
});

describe('Select', () => {
  it('renders a labeled native select with its options', () => {
    const html = renderToStaticMarkup(
      <Select label="City" id="city">
        <option value="del">Delhi</option>
      </Select>,
    );
    expect(html).toContain('<label');
    expect(html).toContain('for="city"');
    expect(html).toContain('<select');
    expect(html).toContain('<option value="del">Delhi</option>');
  });
});

describe('Badge', () => {
  const cases = [
    { tone: 'veg', marker: 'text-[var(--color-accent)]' },
    { tone: 'nonveg', marker: 'text-[var(--color-nonveg)]' },
    { tone: 'info', marker: 'text-[var(--brand-strong)]' },
    { tone: 'warn', marker: 'text-[var(--color-allergen)]' },
    { tone: 'success', marker: 'text-[var(--color-rating)]' },
  ] as const;

  it.each(cases)('tone $tone renders its token class', ({ tone, marker }) => {
    const html = renderToStaticMarkup(<Badge tone={tone}>Veg</Badge>);
    expect(html).toContain(marker);
    expect(html).toContain('rounded-[var(--radius-sm)]');
  });
});

describe('Chip', () => {
  it('is a toggle button exposing aria-pressed', () => {
    const off = renderToStaticMarkup(<Chip>Veg</Chip>);
    const on = renderToStaticMarkup(<Chip selected>Veg</Chip>);
    expect(off).toContain('<button');
    expect(off).toContain('aria-pressed="false"');
    expect(on).toContain('aria-pressed="true"');
  });

  it('selected state uses the brand tint fill', () => {
    const on = renderToStaticMarkup(<Chip selected>Veg</Chip>);
    expect(on).toContain('bg-[var(--color-surface-brand-tint)]');
    expect(on).toContain('text-[var(--brand-strong)]');
  });

  it('uses the full radius pill and the 44px target', () => {
    const html = renderToStaticMarkup(<Chip>Veg</Chip>);
    expect(html).toContain('rounded-[var(--radius-full)]');
    expect(html).toContain('min-h-11');
  });
});

describe('Skeleton', () => {
  it('renders a shimmer block that respects reduced motion', () => {
    const html = renderToStaticMarkup(<Skeleton className="h-4 w-24" />);
    expect(html).toContain('<div');
    expect(html).toContain('animate-pulse');
    expect(html).toContain('motion-reduce:animate-none');
    expect(html).toContain('bg-[var(--surface-muted)]');
    expect(html).toContain('h-4 w-24');
  });
});

describe('Spinner', () => {
  it('exposes role status with a screen reader label', () => {
    const html = renderToStaticMarkup(<Spinner label="Loading menu" />);
    expect(html).toContain('role="status"');
    expect(html).toContain('animate-spin');
    expect(html).toContain('motion-reduce:animate-none');
    expect(html).toContain('sr-only');
    expect(html).toContain('Loading menu');
  });
});
