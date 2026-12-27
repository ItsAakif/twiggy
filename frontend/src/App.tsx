// App root: providers plus the three-route switch. '/' is the public landing
// page, '/auth' the login and signup form, '/app' the authenticated shell.
// Anonymous visitors hitting /app are redirected to /auth, authenticated
// visitors hitting /auth are redirected to /app, and unknown paths fall back
// to the landing page. While a stored token is being restored the app shows a
// quiet waiting state instead of flashing a route. Routing is the hand-rolled
// History-API helper in utils/router (no router dependency).

import { useEffect, useState, type CSSProperties } from 'react';
import { CartPanel } from './components/CartPanel';
import { ChatSidePanel } from './components/chat/ChatSidePanel';
import { UsageMeter } from './components/chat/UsageMeter';
import { ResizeHandle, storedWidth, storeWidth } from './components/ResizeHandle';
import { Shell, type View } from './components/Shell';
import { Button } from './components/ui';
import { AuthProvider, useAuth } from './state/auth';
import { CartProvider, useCart } from './state/cart';
import { ChatProvider } from './state/chat';
import { AuthView } from './views/AuthView';
import { BrowseView } from './views/BrowseView';
import { ChatView } from './views/ChatView';
import { LandingView } from './views/LandingView';
import { MenuView } from './views/MenuView';
import { OrdersView } from './views/OrdersView';
import { ProfileView } from './views/ProfileView';
import { StatusView } from './views/StatusView';
import { formatInr } from './utils/money';
import { currentPath, navigate, usePath } from './utils/router';

const PANEL_WIDTH_KEY = 'twiggy.panelWidth';
const PANEL_MIN = 300;
const PANEL_MAX = 560;
const PANEL_DEFAULT = 380;

function CartBar({ onOpen }: { onOpen: () => void }) {
  const { cart } = useCart();
  if (!cart || cart.is_empty) {
    return null;
  }
  return (
    <div className="cart-bar">
      <p className="label-md tnum">
        Total {formatInr(cart.total_inr)}
        <span className="hint">
          {' '}
          ({cart.item_count} {cart.item_count === 1 ? 'item' : 'items'})
        </span>
      </p>
      <Button variant="primary" className="btn-small" onClick={onOpen}>
        View cart
      </Button>
    </div>
  );
}

function RestoringScreen() {
  return (
    <p className="p-8 text-center text-sm text-[var(--text-muted)]">
      Restoring your session...
    </p>
  );
}

function UnreachableScreen() {
  const { retryRestore } = useAuth();
  return (
    <div className="flex min-h-screen flex-col items-center justify-center gap-4 p-8 text-center">
      <p role="alert" className="text-sm text-[var(--text)]">
        Cannot reach the server right now. Your session and your chat are kept.
      </p>
      <Button variant="primary" onClick={retryRestore}>
        Retry
      </Button>
    </div>
  );
}

function AuthenticatedApp() {
  const { profile, logout, demoName } = useAuth();
  const { cart } = useCart();
  const [view, setView] = useState<View>('chat');
  const [menuId, setMenuId] = useState<string | null>(null);
  const [cartOpen, setCartOpen] = useState(false);
  const [panelWidth, setPanelWidth] = useState(() =>
    storedWidth(PANEL_WIDTH_KEY, PANEL_DEFAULT, PANEL_MIN, PANEL_MAX),
  );

  // The route switch only renders this tree when authenticated; the profile
  // guard is a safety net for the interval between status and profile updates.
  if (!profile) {
    return null;
  }

  const itemCount = cart?.item_count ?? 0;

  return (
    <Shell
      city={profile.city}
      activeView={view}
      onNavigate={setView}
      profile={{
        diet: profile.diet,
        city: profile.city,
        budget: profile.default_budget_inr,
      }}
      demoName={demoName}
      navExtra={
        <button
          type="button"
          onClick={() => navigate('/status', { from: currentPath() })}
          className={[
            'flex min-h-11 w-full items-center justify-start',
            'rounded-[var(--radius-full)] border border-transparent px-4',
            'text-sm font-medium text-[var(--text-muted)]',
            'transition-colors hover:bg-[var(--surface-muted)]',
            'focus-visible:outline-2 focus-visible:outline-[var(--brand-strong)]',
          ].join(' ')}
        >
          Status
        </button>
      }
      footer={<UsageMeter />}
      actions={
        <>
          <button
            type="button"
            className="btn btn-secondary btn-small cart-toggle"
            aria-expanded={cartOpen}
            onClick={() => setCartOpen((current) => !current)}
          >
            Cart ({itemCount})
          </button>
          <Button
            variant="secondary"
            className="btn-small"
            onClick={() => {
              logout();
              navigate('/');
            }}
          >
            Log out
          </Button>
        </>
      }
    >
      <div
        className="app-body relative"
        style={{ '--panel-width': `${panelWidth}px` } as CSSProperties}
      >
        <main className="app-main">
          {view === 'chat' ? <ChatView onViewOrders={() => setView('orders')} /> : null}
          {view === 'browse' ? (
            <BrowseView
              onOpenMenu={(restaurantId) => {
                setMenuId(restaurantId);
                setView('menu');
              }}
            />
          ) : null}
          {view === 'menu' && menuId ? (
            <MenuView restaurantId={menuId} onBack={() => setView('browse')} />
          ) : null}
          {view === 'orders' ? <OrdersView /> : null}
          {view === 'profile' ? <ProfileView /> : null}
        </main>

        {/* The chat view carries the flagship tabbed right panel (Cart and
            Orders); the other views keep the plain cart panel. The panel must
            live here, not inside ChatView, because this grid owns the right
            column and the cart panel would otherwise render beside it. */}
        {view === 'chat' ? (
          <ChatSidePanel
            open={cartOpen}
            onClose={() => setCartOpen(false)}
            onViewOrders={() => {
              setView('orders');
              setCartOpen(false);
            }}
          />
        ) : (
          <CartPanel
            open={cartOpen}
            onClose={() => setCartOpen(false)}
            onViewOrders={() => {
              setView('orders');
              setCartOpen(false);
            }}
          />
        )}

        {/* Drag the boundary to resize the right panel; the main column is
            minmax(0, 1fr), so every section adjusts live. Keyboard: arrows. */}
        <ResizeHandle
          value={panelWidth}
          min={PANEL_MIN}
          max={PANEL_MAX}
          direction={-1}
          onChange={setPanelWidth}
          onCommit={(next) => storeWidth(PANEL_WIDTH_KEY, next)}
          label="Resize cart panel"
          className="hidden md:block"
          style={{ left: 'calc(100% - min(var(--panel-width), 34vw) - 4px)' }}
        />
      </div>

      <CartBar onOpen={() => setCartOpen(true)} />
    </Shell>
  );
}

function RoutedApp() {
  const path = usePath();
  const { status } = useAuth();

  // Redirects resolve during render so the destination paints immediately;
  // an effect then syncs the address bar. Resolving in an effect instead
  // would race the popstate listener attachment (child effects run first)
  // and could leave a blank screen with a changed URL.
  let effective = path;
  if (status !== 'restoring' && status !== 'unreachable') {
    const authed = status === 'authenticated';
    if (path === '/app' && !authed) {
      effective = '/auth';
    } else if (path === '/auth' && authed) {
      effective = '/app';
    } else if (path !== '/' && path !== '/auth' && path !== '/app' && path !== '/status') {
      effective = '/';
    }
  }

  useEffect(() => {
    if (effective !== path) {
      navigate(effective);
    }
  }, [effective, path]);

  if (status === 'restoring') {
    return <RestoringScreen />;
  }
  if (status === 'unreachable') {
    return <UnreachableScreen />;
  }
  const authed = status === 'authenticated';

  if (effective === '/app') {
    return authed ? <AuthenticatedApp /> : null;
  }
  if (effective === '/auth') {
    return authed ? null : <AuthView />;
  }
  if (effective === '/status') {
    return <StatusView />;
  }
  return <LandingView />;
}

export default function App() {
  return (
    <AuthProvider>
      <CartProvider>
        <ChatProvider>
          <RoutedApp />
        </ChatProvider>
      </CartProvider>
    </AuthProvider>
  );
}
