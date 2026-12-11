let token = sessionStorage.getItem("access") || "";
export const setToken = (t) => { token = t; t ? sessionStorage.setItem("access", t) : sessionStorage.removeItem("access"); };
export async function api(path, opts = {}) {
  const res = await fetch("/api" + path, {
    ...opts,
    headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw Object.assign(new Error(data.error || data.detail || res.statusText), { data, status: res.status });
  return data;
}
