// Carries a landing-page request card's text into the chat composer across
// navigation, including the /auth detour for anonymous visitors: the card
// stores its text, the chat view reads it once on mount and prefills the
// draft. sessionStorage (not localStorage) so a pending ask dies with the tab.

const KEY = 'twiggy.pendingAsk';

export function setPendingAsk(text: string): void {
  try {
    sessionStorage.setItem(KEY, text);
  } catch {
    // Storage blocked: the click still navigates, the text is simply lost.
  }
}

export function takePendingAsk(): string | null {
  try {
    const text = sessionStorage.getItem(KEY);
    if (text) {
      sessionStorage.removeItem(KEY);
    }
    return text;
  } catch {
    return null;
  }
}
