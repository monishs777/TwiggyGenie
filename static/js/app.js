async function apiFetch(url, options = {}) {
  const res = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || `Request failed (${res.status})`);
  }
  return data;
}

async function updateCartBadge() {
  const badge = document.getElementById("cart-badge");
  if (!badge) return;
  try {
    const cart = await apiFetch("/api/cart");
    const count = (cart.items || []).reduce((sum, item) => sum + item.quantity, 0);
    badge.textContent = count;
  } catch {
    badge.textContent = "0";
  }
}

async function logoutUser() {
  await apiFetch("/api/auth/logout", { method: "POST" });
  window.location.href = "/login";
}

document.addEventListener("DOMContentLoaded", () => {
  updateCartBadge();
});
