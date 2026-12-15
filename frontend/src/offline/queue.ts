/**
 * Offline queue (docs/architecture/04-fluxuri.md §8).
 * Photos and drafts are written to IndexedDB BEFORE any network call and are removed only
 * after the server confirmed them. Each request carries an Idempotency-Key (safe to replay)
 * and X-CCC-Queued, so the server refuses approvals that come from the queue.
 */
import { api, ApiError } from "../api/client";
import type { AttachmentOut } from "../api/types";

export type OpKind = "upload" | "seal" | "incident" | "request" | "visit";

export interface QueuedFile { purpose: string; file: Blob; filename: string; sha256?: string }

export interface QueuedOp {
  id: string;
  kind: OpKind;
  label: string;
  transportId?: string;
  purpose?: string;
  file?: Blob;
  filename?: string;
  sha256?: string;
  capturedAt?: string;
  sealNumber?: string;
  body?: Record<string, unknown>;
  /** kind "request": a plain POST that the server accepts from the queue (visitor entry/exit, guard journal). */
  path?: string;
  /** kind "visit": gate entry/exit POST, then its photos (attached to the visit the server returns). */
  files?: QueuedFile[];
  createdAt: string;
  state: "pending" | "conflict";
  error?: string;
  attempts: number;
}

const DB = "ccc-offline";
const STORE = "ops";
let dbp: Promise<IDBDatabase> | null = null;
const listeners = new Set<() => void>();
let snapshot: QueuedOp[] = [];

function open(): Promise<IDBDatabase> {
  if (!dbp) {
    dbp = new Promise((resolve, reject) => {
      if (typeof indexedDB === "undefined") return reject(new Error("no indexedDB"));
      const req = indexedDB.open(DB, 1);
      req.onupgradeneeded = () => req.result.createObjectStore(STORE, { keyPath: "id" });
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
  }
  return dbp;
}

function tx<T>(mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  return open().then(
    (db) =>
      new Promise<T>((resolve, reject) => {
        const t = db.transaction(STORE, mode);
        const r = fn(t.objectStore(STORE));
        t.oncomplete = () => resolve(r.result);
        t.onerror = () => reject(t.error);
      }),
  );
}

async function refresh() {
  try {
    snapshot = ((await tx("readonly", (s) => s.getAll())) as QueuedOp[]).sort((a, b) => a.createdAt.localeCompare(b.createdAt));
  } catch {
    snapshot = [];
  }
  listeners.forEach((l) => l());
}

export function subscribe(fn: () => void) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}
export const getOps = () => snapshot;

export async function sha256Hex(blob: Blob): Promise<string | undefined> {
  try {
    const buf = await crypto.subtle.digest("SHA-256", await blob.arrayBuffer());
    return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, "0")).join("");
  } catch {
    return undefined;
  }
}

const newId = () => (crypto.randomUUID ? crypto.randomUUID() : `${Date.now()}-${Math.random().toString(16).slice(2)}`);

function headers(op: QueuedOp, step: string) {
  return { "Idempotency-Key": `${op.id}:${step}`, "X-CCC-Queued": "1" };
}

async function uploadStep(op: QueuedOp, purpose: string): Promise<AttachmentOut> {
  const form = new FormData();
  form.append("file", op.file as Blob, op.filename ?? "foto.jpg");
  form.append("entity_type", "transport");
  form.append("entity_id", op.transportId as string);
  form.append("purpose", purpose);
  if (op.sha256) form.append("client_sha256", op.sha256);
  if (op.capturedAt) form.append("client_captured_at", op.capturedAt);
  return api<AttachmentOut>("POST", "/attachments", form, headers(op, "upload"));
}

async function execute(op: QueuedOp): Promise<unknown> {
  if (op.kind === "upload") return uploadStep(op, op.purpose as string);
  if (op.kind === "seal") {
    const photo = await uploadStep(op, "seal_installed");
    return api("POST", `/transports/${op.transportId}/seals`, { seal_number: op.sealNumber, photo_attachment_id: photo.id }, headers(op, "seal"));
  }
  if (op.kind === "request") return api("POST", op.path as string, { ...op.body, client_at: op.createdAt }, headers(op, "request"));
  if (op.kind === "visit") {
    // replay-safe: the same keys return the same visit and the same attachments
    const visit = await api<{ id: string }>("POST", op.path as string, { ...op.body, client_at: op.createdAt }, headers(op, "request"));
    for (const [i, f] of (op.files ?? []).entries()) {
      const form = new FormData();
      form.append("file", f.file, f.filename);
      form.append("entity_type", "visit");
      form.append("entity_id", visit.id);
      form.append("purpose", f.purpose);
      if (f.sha256) form.append("client_sha256", f.sha256);
      form.append("client_captured_at", op.createdAt);
      await api<AttachmentOut>("POST", "/attachments", form, headers(op, `photo-${i}`));
    }
    return visit;
  }
  return api("POST", "/incidents", op.body, headers(op, "incident"));
}

let running: Promise<void> | null = null;

/** Send everything pending, oldest first. Stops at the first network failure. */
export function flush(): Promise<void> {
  if (!running) {
    running = (async () => {
      await refresh();
      for (const op of snapshot.filter((o) => o.state === "pending")) {
        try {
          await execute(op);
          await tx("readwrite", (s) => s.delete(op.id));
        } catch (e) {
          if (e instanceof ApiError && e.status >= 400 && e.status < 500 && e.status !== 401 && e.code !== "checksum_mismatch") {
            // The server refused it for a reason a person must look at; keep it, never drop it.
            await tx("readwrite", (s) => s.put({ ...op, state: "conflict", error: e.code, attempts: op.attempts + 1 }));
          } else {
            await tx("readwrite", (s) => s.put({ ...op, attempts: op.attempts + 1 }));
            break; // offline, server down or session expired: try again later
          }
        }
      }
      await refresh();
    })().finally(() => {
      running = null;
    });
  }
  return running;
}

/**
 * Save first, then try to send. Returns the server result, or "queued" when it will be
 * sent later. If the browser has no IndexedDB, the request is sent directly.
 */
export async function submit(op: Omit<QueuedOp, "id" | "createdAt" | "state" | "attempts">): Promise<unknown | "queued"> {
  const full: QueuedOp = { ...op, id: newId(), createdAt: new Date().toISOString(), state: "pending", attempts: 0 };
  if (full.file) full.sha256 = await sha256Hex(full.file);
  if (full.files) full.files = await Promise.all(full.files.map(async (f) => ({ ...f, sha256: await sha256Hex(f.file) })));
  try {
    await tx("readwrite", (s) => s.put(full));
  } catch {
    return execute(full);
  }
  await refresh();
  try {
    const result = await execute(full);
    await tx("readwrite", (s) => s.delete(full.id));
    await refresh();
    return result;
  } catch (e) {
    if (e instanceof ApiError && e.status >= 400 && e.status < 500 && e.status !== 401) {
      // A direct refusal (e.g. seal number already used): tell the person now, do not queue.
      await tx("readwrite", (s) => s.delete(full.id));
      await refresh();
      throw e;
    }
    return "queued";
  }
}

export async function discard(id: string) {
  await tx("readwrite", (s) => s.delete(id));
  await refresh();
}

export async function retry(id: string) {
  const op = snapshot.find((o) => o.id === id);
  if (op) await tx("readwrite", (s) => s.put({ ...op, state: "pending", error: undefined }));
  await flush();
}

export function startSync() {
  void refresh().then(() => flush());
  window.addEventListener("online", () => void flush());
  setInterval(() => {
    if (navigator.onLine && snapshot.some((o) => o.state === "pending")) void flush();
  }, 20000);
}
