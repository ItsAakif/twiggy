import { describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import App from './App';

// Smoke test for the first load: with no token in memory (the initial state, and
// the state after any page reload), the app must render the auth screen and none
// of the authenticated shell.
describe('app first load', () => {
  it('renders the auth screen when there is no session', () => {
    const html = renderToStaticMarkup(<App />);
    expect(html).toContain('Twiggy Genie');
    expect(html).toContain('Log in');
    expect(html).toContain('Create account');
    expect(html).toContain('Email');
    expect(html).toContain('Password');
    expect(html).not.toContain('Your cart');
    expect(html).not.toContain('Ask Genie');
  });
});
