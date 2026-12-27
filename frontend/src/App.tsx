// App shell: state-based views (no router), the persistent cart panel on
// desktop, and the cart drawer or bottom sheet below the lg breakpoint. The
// header and navigation frame live in components/Shell.

import { useState } from 'react';
import { CartPanel } from './components/CartPanel';
import { ChatSidePanel } from './components/chat/ChatSidePanel';
import { Shell, type View } from './components/Shell';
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
import { formatInr } from './utils/money';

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

function AuthenticatedApp() {
  const { status, profile, logout } = useAuth();
  const { cart } = useCart();
  const [view, setView] = useState<View>('chat');
  const [menuId, setMenuId] = useState<string | null>(null);
  const [cartOpen, setCartOpen] = useState(false);

  // A stored token is being exchanged for the profile; show a quiet waiting
  // state instead of flashing the login screen on every reload.
  if (status === 'restoring') {
    return (
      <p className="p-8 text-center text-sm text-[var(--text-muted)]">
        Restoring your session...
      </p>
    );
  }

  if (status !== 'authenticated' || !profile) {
    return <AuthView />;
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
          <Button variant="secondary" className="btn-small" onClick={logout}>
            Log out
          </Button>
        </>
      }
    >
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
      </div>

      <CartBar onOpen={() => setCartOpen(true)} />
    </Shell>
  );
}

export default function App() {
  return (
    <AuthProvider>
      <CartProvider>
        <ChatProvider>
          <AuthenticatedApp />
        </ChatProvider>
      </CartProvider>
    </AuthProvider>
  );
}
