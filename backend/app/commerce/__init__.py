"""Commerce services: catalogue, cart, confirmations, orders and the simulator.

Why the package boundary: REST routes and MCP tools are both thin adapters over
these functions, so a behaviour can only be implemented once. Layering is
router -> commerce -> guardrails -> core, and every service takes the caller
context as a parameter instead of reading it from a global.

Modules:
    eta             haversine and dish ETA, mirroring the SQL function
    restaurants     cities, restaurant search, menus, dish search
    carts           one active cart per user, line snapshots, cart_hash
    confirmations   preview mint and the transactional consume used by place_order
    orders          place, track, cancel, list, with snapshot rows
    simulator       schedule builder and the pure status resolver
    schemas         request and response models, UserContext
    router          phase 1 catalog routes
"""

from __future__ import annotations

__all__ = [
    "carts",
    "confirmations",
    "eta",
    "orders",
    "restaurants",
    "router",
    "schemas",
    "simulator",
]
