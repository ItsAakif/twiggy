// Display formatting for statuses, diets, times and ETAs. Sentence case everywhere.

const STATUS_LABELS: Record<string, string> = {
  PLACED: 'Placed',
  ACCEPTED: 'Accepted',
  PREPARING: 'Preparing',
  OUT_FOR_DELIVERY: 'Out for delivery',
  DELIVERED: 'Delivered',
  CANCELLED: 'Cancelled',
};

export function statusLabel(status: string): string {
  return STATUS_LABELS[status] ?? status.toLowerCase();
}

const DIET_LABELS: Record<string, string> = {
  veg: 'Veg',
  jain: 'Jain',
  eggetarian: 'Eggetarian',
  nonveg: 'Non-veg',
};

export function dietLabel(diet: string): string {
  return DIET_LABELS[diet] ?? diet;
}

export function vegTypeLabel(vegType: string): string {
  if (vegType === 'veg') return 'Veg';
  if (vegType === 'egg') return 'Egg';
  return 'Non-veg';
}

export function spiceLabel(level: number): string {
  if (level <= 1) return 'Mild';
  if (level <= 3) return 'Medium';
  return 'Spicy';
}

export function formatEta(minutes: number): string {
  return `${minutes} min`;
}

export function formatClock(iso: string): string {
  return new Intl.DateTimeFormat('en-IN', {
    hour: 'numeric',
    minute: '2-digit',
    hour12: true,
  }).format(new Date(iso));
}

// "Today, 8:45 PM" for the current day, "12 Jan, 8:45 PM" otherwise.
export function formatDayTime(iso: string): string {
  const date = new Date(iso);
  const time = formatClock(iso);
  if (date.toDateString() === new Date().toDateString()) {
    return `Today, ${time}`;
  }
  const day = new Intl.DateTimeFormat('en-IN', {
    day: 'numeric',
    month: 'short',
  }).format(date);
  return `${day}, ${time}`;
}

export function shortId(id: string): string {
  return id.slice(0, 8);
}

export function warningText(warning: {
  message?: string;
  [key: string]: unknown;
}): string {
  return typeof warning.message === 'string' && warning.message.length > 0
    ? warning.message
    : 'This cart needs attention before ordering.';
}
