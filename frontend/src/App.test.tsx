// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import App from './App';
import { TOKEN_STORAGE_KEY } from './api/http';

// Smoke tests for the first load. With no stored token the app renders the
// auth screen; with a stored token (the state after a page reload now that
// sessions persist) the first render shows the quiet restoring state while
// /me runs, never a flash of the login form. Static markup does not run
// effects, so the restoring state is exactly what the first paint shows.
describe('app first load', () => {
  afterEach(() => {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
  });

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

  it('shows the restoring state on reload when a token is stored', () => {
    localStorage.setItem(TOKEN_STORAGE_KEY, 'jwt-stored');
    const html = renderToStaticMarkup(<App />);
    expect(html).toContain('Restoring your session');
    expect(html).not.toContain('Log in');
    expect(html).not.toContain('Your cart');
  });
});
