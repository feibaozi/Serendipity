

export function textCutoff(asOf: string) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(asOf)) return asOf;
  const end = `${asOf}T23:59:59.999+08:00`;
  const now = Date.now();
  return now >= Date.parse(`${asOf}T00:00:00+08:00`) && now < Date.parse(end)
    ? new Date(now).toISOString() : end;
}

export interface ApiResponse<T> {
  ok: boolean;
  data: T | null;
  error: string | null;
}

export async function getJson<T>(url: string): Promise<T> {
  const response = await fetch(url, { cache: 'no-store' });
  if (!response.ok) {
    throw new Error(`${url} failed: ${response.status}`);
  }
  return response.json();
}

export async function postJson<T>(url: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method: 'POST' };
  if (body !== undefined) {
    init.headers = { 'Content-Type': 'application/json' };
    init.body = JSON.stringify(body);
  }
  const response = await fetch(url, init);
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(`${url} failed: ${response.status}${detail ? ` · ${detail.slice(0, 500)}` : ''}`);
  }
  return response.json();
}

export async function deleteJson<T>(url: string): Promise<T> {
  const response = await fetch(url, { method: 'DELETE' });
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(`${url} failed: ${response.status}${detail ? ` · ${detail.slice(0, 500)}` : ''}`);
  }
  return response.json();
}

export async function putJson<T>(url: string, body?: unknown): Promise<T> {
  const init: RequestInit = { method: 'PUT' };
  if (body !== undefined) {
    init.headers = { 'Content-Type': 'application/json' };
    init.body = JSON.stringify(body);
  }
  const response = await fetch(url, init);
  if (!response.ok) {
    const detail = await response.text();
    throw new Error(`${url} failed: ${response.status}${detail ? ` · ${detail.slice(0, 500)}` : ''}`);
  }
  return response.json();
}
