/* DES-030.4 — trusted runtime build identity, never inferred from assets. */
export function formatBuildIdentity(status) {
  const b = status?.build;
  if (status?.ready !== true || !b ||
      !/^(?:(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)|0\.3\.(?:[1-9]|1[0-2])\.[1-9]\d*)$/.test(b.version ?? "") ||
      !/^[a-f0-9]{40}$/i.test(b.source_sha ?? "") ||
      !["development", "release", "internal"].includes(b.build_type) ||
      typeof b.dirty !== "boolean") return "Version UNKNOWN";
  return `v${b.version} · ${b.source_sha.slice(0, 7)} · ${b.build_type}${b.dirty ? " (dirty)" : ""}`;
}

export function monitorBuildIdentity(element, {
  fetchRef = globalThis.fetch?.bind(globalThis),
  windowRef = globalThis.window,
  documentRef = globalThis.document,
  intervalMs = 10000,
  endpoint = "/status",
} = {}) {
  if (!element || !fetchRef) return () => {};
  let generation = 0, stopped = false, pending;
  const refresh = async () => {
    const id = ++generation;
    pending?.abort();
    const controller = new AbortController();
    pending = controller;
    const timeout = setTimeout(() => controller.abort(), 4000);
    try {
      const response = await fetchRef(endpoint, { cache: "no-store", signal: controller.signal });
      if (!response.ok) throw new Error("Unavailable");
      const label = formatBuildIdentity(await response.json());
      if (!stopped && id === generation) {
        element.textContent = label;
        element.title = ""; // Full SHA remains available from /status.
      }
    } catch {
      if (!stopped && id === generation) element.textContent = "Version UNKNOWN · unavailable";
    } finally { clearTimeout(timeout); }
  };
  const offline = () => {
    ++generation;
    pending?.abort();
    element.textContent = "Version UNKNOWN · offline";
  };
  const visible = () => { if (!documentRef?.hidden) refresh(); };
  windowRef?.addEventListener("online", refresh);
  windowRef?.addEventListener("offline", offline);
  windowRef?.addEventListener("pageshow", refresh);
  documentRef?.addEventListener("visibilitychange", visible);
  const timer = setInterval(visible, intervalMs);
  refresh();
  return () => {
    stopped = true;
    pending?.abort();
    clearInterval(timer);
    windowRef?.removeEventListener("online", refresh);
    windowRef?.removeEventListener("offline", offline);
    windowRef?.removeEventListener("pageshow", refresh);
    documentRef?.removeEventListener("visibilitychange", visible);
  };
}
