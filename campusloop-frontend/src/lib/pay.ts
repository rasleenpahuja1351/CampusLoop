"use client";

import { post } from "./api";

/** What the backend returns from /party/{id}/pay, /deals/{id}/checkout and /windows/{id}/order. */
export type PayOrder = {
  razorpay_order_id: string;
  amount: number;
  currency: string;
  key_id: string | null;
  simulated: boolean;
  upi_intent?: string;
};

declare global {
  interface Window {
    Razorpay?: new (opts: Record<string, unknown>) => { open: () => void };
  }
}

function loadRazorpay(): Promise<boolean> {
  if (window.Razorpay) return Promise.resolve(true);
  return new Promise((resolve) => {
    const s = document.createElement("script");
    s.src = "https://checkout.razorpay.com/v1/checkout.js";
    s.onload = () => resolve(true);
    s.onerror = () => resolve(false);
    document.body.appendChild(s);
  });
}

/**
 * Pay one share. With Razorpay test keys on the backend this opens Razorpay Checkout (UPI first)
 * and verifies the signature; without keys (simulated) it uses the demo "mark as paid" endpoint.
 */
export async function payOrder(order: PayOrder, description: string): Promise<void> {
  if (order.simulated || !order.key_id) {
    await post(`/payments/${order.razorpay_order_id}/demo-paid`);
    return;
  }
  const ok = await loadRazorpay();
  if (!ok) {
    await post(`/payments/${order.razorpay_order_id}/demo-paid`);
    return;
  }
  await new Promise<void>((resolve, reject) => {
    const rz = new window.Razorpay!({
      key: order.key_id,
      order_id: order.razorpay_order_id,
      amount: order.amount,
      currency: order.currency,
      name: "Swiggy CampusLoop",
      description,
      theme: { color: "#FC8019" },
      config: { display: { preferences: { show_default_blocks: true } } },
      handler: async (r: { razorpay_order_id: string; razorpay_payment_id: string; razorpay_signature: string }) => {
        try {
          await post("/payments/verify", r);
          resolve();
        } catch (e) {
          reject(e);
        }
      },
      modal: { ondismiss: () => reject(new Error("Payment cancelled")) },
    });
    rz.open();
  });
}
