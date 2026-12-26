import React, { createContext, useCallback, useContext, useEffect, useState } from "react";
import { cartApi } from "../api/cart";
import { useAuth } from "./AuthContext";
import type { CartRead } from "../types/api";

const EMPTY_CART: CartRead = {
  id: null,
  restaurant_id: null,
  restaurant_name: null,
  restaurant_is_open: null,
  items: [],
  item_count: 0,
  subtotal: 0,
  delivery_fee: 0,
  total_amount: 0,
  distance_km: null,
  travel_minutes: null,
  prep_minutes: null,
  eta_minutes: null,
  eta_available: false,
  eta_note: "Cart is empty.",
};

interface CartContextValue {
  cart: CartRead;
  loading: boolean;
  refreshCart: () => Promise<CartRead>;
  addToCart: (dishId: string, quantity?: number) => Promise<CartRead>;
  updateQuantity: (itemId: number, quantity: number) => Promise<CartRead>;
  removeItem: (itemId: number) => Promise<CartRead>;
  clearCart: () => Promise<CartRead>;
}

const CartContext = createContext<CartContextValue | null>(null);

export function CartProvider({ children }: { children: React.ReactNode }) {
  const { user, token } = useAuth();
  const [cart, setCart] = useState<CartRead>(EMPTY_CART);
  const [loading, setLoading] = useState(false);

  const refreshCart = useCallback(async () => {
    if (!token) {
      setCart(EMPTY_CART);
      return EMPTY_CART;
    }
    setLoading(true);
    try {
      const next = await cartApi.get();
      setCart(next);
      return next;
    } finally {
      setLoading(false);
    }
  }, [token]);

  useEffect(() => {
    if (user && token) {
      refreshCart().catch(() => setCart(EMPTY_CART));
    } else {
      setCart(EMPTY_CART);
    }
  }, [user, token, refreshCart]);

  const addToCart = useCallback(async (dishId: string, quantity = 1) => {
    const next = await cartApi.addItem(dishId, quantity);
    setCart(next);
    return next;
  }, []);

  const updateQuantity = useCallback(async (itemId: number, quantity: number) => {
    const next = await cartApi.updateItem(itemId, quantity);
    setCart(next);
    return next;
  }, []);

  const removeItem = useCallback(async (itemId: number) => {
    const next = await cartApi.removeItem(itemId);
    setCart(next);
    return next;
  }, []);

  const clearCart = useCallback(async () => {
    let latest = cart;
    for (const item of cart.items) {
      latest = await cartApi.removeItem(item.id);
    }
    setCart(latest);
    return latest;
  }, [cart]);

  return (
    <CartContext.Provider
      value={{
        cart,
        loading,
        refreshCart,
        addToCart,
        updateQuantity,
        removeItem,
        clearCart,
      }}
    >
      {children}
    </CartContext.Provider>
  );
}

export function useCart() {
  const ctx = useContext(CartContext);
  if (!ctx) throw new Error("useCart must be used within CartProvider");
  return ctx;
}
