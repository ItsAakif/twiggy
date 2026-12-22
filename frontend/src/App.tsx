// App shell: state-based views (no router), the 56px header, the persistent cart
// panel on desktop, and the cart drawer or bottom sheet below the lg breakpoint.

import { useState } from 'react';
import { CartPanel } from './components/CartPanel';
import { Button } from './components/ui';
import { AuthProvider, useAuth } from './state/auth';
import { CartProvider, useCart } from './state/cart';
import { ChatProvider } from './state/chat';
import { AuthView } from './views/AuthView';
import { BrowseView } from './views/BrowseView';
import { ChatView } from './views/ChatView';
import { MenuView } from './views/MenuView';
import { OrdersView } from './views/OrdersView';
import { ProfileView } from './views/ProfileView';
import { dietLabel } from './utils/format';
import { formatInr } from './utils/money';

type View = 'chat' | 'browse' | 'menu' | 'orders' | 'profile';

const NAV_ITEMS: { view: View; label: string }[] = [
  { view: 'chat', label: 'Chat' },
  { view: 'browse', label: 'Browse' },
  { view: 'orders', label: 'Orders' },
  { view: 'profile', label: 'Profile' },
];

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

function Shell() {
  const { status, profile, logout } = useAuth();
  const { cart } = useCart();
  const [view, setView] = useState<View>('chat');
  const [menuId, setMenuId] = useState<string | null>(null);
  const [cartOpen, setCartOpen] = useState(false);

  if (status !== 'authenticated' || !profile) {
    return <AuthView />;
  }

  const itemCount = cart?.item_count ?? 0;

  return (
    <div className="app-shell">
      <header className="app-header">
        <span className="brand">
          <span className="brand-mark" aria-hidden="true">
            T
          </span>
          Twiggy Genie
        </span>

        <nav className="nav" aria-label="Main">
          {NAV_ITEMS.map((item) => (
            <button
              key={item.view}
              type="button"
              className="nav-button"
              aria-current={view === item.view ? 'page' : undefined}
              onClick={() => setView(item.view)}
            >
              {item.label}
            </button>
          ))}
        </nav>

        <div className="header-context">
          <span className="hint">
            {profile.city}, {dietLabel(profile.diet)}
          </span>
          <button
            type="button"
            className="btn btn-secondary btn-small cart-toggle"
            aria-expanded={cartOpen}
            onClick={() => setCartOpen((current) => !current)}
          >
            Cart ({itemCount})
          </button>
          <Button variant="secondary" className="btn-small" onClick={logout}>
            Log out
          </Button>
        </div>
      </header>

      <div className="app-body">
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

        <CartPanel
          open={cartOpen}
          onClose={() => setCartOpen(false)}
          onViewOrders={() => {
            setView('orders');
            setCartOpen(false);
          }}
        />
      </div>

      <CartBar onOpen={() => setCartOpen(true)} />
    </div>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <CartProvider>
        <ChatProvider>
          <Shell />
        </ChatProvider>
      </CartProvider>
    </AuthProvider>
  );
}
