const BASE = import.meta.env.VITE_API_URL || "http://localhost:8000";
export const token = {
  get: () => localStorage.getItem("token"),
  set: (t) => (t ? localStorage.setItem("token", t) : localStorage.removeItem("token")),
};
export async function api(path, body, method = body ? "POST" : "GET") {
  const form = body instanceof FormData;
  const headers = {};
  if (token.get()) headers.Authorization = `Bearer ${token.get()}`;
  if (body && !form) headers["Content-Type"] = "application/json";
  const res = await fetch(BASE + path, { method, headers, body: form ? body : body && JSON.stringify(body) });
  if (!res.ok) {
    if (res.status === 401 && path !== "/auth/login") { token.set(null); location.reload(); }
    const e = await res.json().catch(() => ({}));
    throw new Error(typeof e.detail === "string" ? e.detail : "Request failed. Check the fields and try again.");
  }
  const ct = res.headers.get("content-type") || "";
  return ct.includes("pdf") || ct.startsWith("image/") ? res.blob() : res.json();
}
