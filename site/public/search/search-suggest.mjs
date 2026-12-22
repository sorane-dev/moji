/**
 * Realtime search autocomplete for moji search pages.
 * Calls `/api/v1/suggest` with debouncing, renders keyboard-navigable
 * suggestions without inline scripts/HTML injection, and dynamically loads
 * Bunsen WOFF2 glyph subsets for suggested characters.
 */

import { loadBunsenGlyphs } from "./bunsen-font.mjs";

const DEFAULT_DEBOUNCE_MS = 150;
const DEFAULT_LIMIT = 10;

export function buildSuggestUrl(query, version = "", limit = DEFAULT_LIMIT) {
  if (typeof query !== "string") return null;
  const trimmed = query.trim();
  if (!trimmed) return null;
  const params = new URLSearchParams();
  params.set("q", trimmed);
  params.set("limit", String(Math.max(1, Math.min(20, limit || DEFAULT_LIMIT))));
  if (typeof version === "string" && version.trim()) {
    params.set("version", version.trim());
  }
  return `/api/v1/suggest?${params.toString()}`;
}

export function appendVersionToHref(href, version = "") {
  if (typeof href !== "string" || !href) return "/search";
  if (typeof version !== "string" || !version.trim()) return href;
  const sep = href.includes("?") ? "&" : "?";
  return `${href}${sep}version=${encodeURIComponent(version.trim())}`;
}

export function initSearchSuggest(options = {}) {
  const root = options.root ?? (typeof document !== "undefined" ? document : null);
  const fetchImpl = options.fetchImpl ?? globalThis.fetch?.bind(globalThis);
  const loadGlyphs = options.loadGlyphs ?? loadBunsenGlyphs;
  const debounceMs = options.debounceMs ?? DEFAULT_DEBOUNCE_MS;

  if (!root || typeof root.querySelector !== "function") {
    return { destroy() {} };
  }
  const input = root.querySelector("#search");
  const listEl = root.querySelector("#search-suggest-list");
  if (!input || !listEl) {
    return { destroy() {} };
  }
  const versionEl = root.querySelector("#version");
  const fieldEl = input.closest?.(".suggest-field") ?? input.parentElement;

  let timer = null;
  let controller = null;
  let activeIndex = -1;
  let itemLinks = [];

  function hideList() {
    listEl.hidden = true;
    input.setAttribute("aria-expanded", "false");
    activeIndex = -1;
    itemLinks = [];
  }

  function setActive(index) {
    if (itemLinks.length === 0) {
      activeIndex = -1;
      return;
    }
    const count = itemLinks.length;
    activeIndex = ((index % count) + count) % count;
    for (let i = 0; i < count; i++) {
      const active = i === activeIndex;
      itemLinks[i].classList.toggle("is-active", active);
      itemLinks[i].setAttribute("aria-selected", active ? "true" : "false");
    }
  }

  function renderItems(items, version) {
    const doc = listEl.ownerDocument ?? document;
    listEl.textContent = "";
    itemLinks = [];
    activeIndex = -1;

    if (!Array.isArray(items) || items.length === 0) {
      hideList();
      return;
    }

    for (const item of items) {
      const li = doc.createElement("li");
      li.setAttribute("role", "presentation");

      const a = doc.createElement("a");
      a.className = "suggest-item";
      a.setAttribute("role", "option");
      a.setAttribute("aria-selected", "false");
      a.href = appendVersionToHref(item.href, version);

      const display = doc.createElement("span");
      display.className = "suggest-display";
      const displayText = typeof item.display === "string" ? item.display : "";
      display.textContent = displayText;
      if (item.kind === "character" || item.kind === "radical") {
        display.classList.add("bunsen-glyph");
        display.setAttribute("data-bunsen-glyph", displayText);
      }

      const meta = doc.createElement("span");
      meta.className = "suggest-meta";
      meta.textContent = typeof item.subtitle === "string" ? item.subtitle : "";

      a.appendChild(display);
      a.appendChild(meta);
      li.appendChild(a);
      listEl.appendChild(li);
      itemLinks.push(a);
    }

    listEl.hidden = false;
    input.setAttribute("aria-expanded", "true");

    if (typeof loadGlyphs === "function") {
      const style = doc.documentElement?.dataset?.glyphFont === "gothic" ? "gothic" : "mincho";
      Promise.resolve(loadGlyphs(listEl, { style })).catch(() => {});
    }
  }

  async function fetchSuggestions() {
    const version = versionEl?.value ?? "";
    const url = buildSuggestUrl(input.value, version);
    if (!url || typeof fetchImpl !== "function") {
      hideList();
      return;
    }
    if (controller) {
      controller.abort();
    }
    controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    const reqController = controller;
    try {
      const res = await fetchImpl(url, {
        method: "GET",
        headers: { Accept: "application/json" },
        signal: reqController?.signal,
      });
      if (!res.ok) {
        hideList();
        return;
      }
      const data = await res.json();
      if (reqController && controller !== reqController) return;
      renderItems(data?.items ?? [], version);
    } catch (err) {
      if (err?.name !== "AbortError") {
        hideList();
      }
    }
  }

  function onInput() {
    if (timer) clearTimeout(timer);
    if (!input.value.trim()) {
      if (controller) controller.abort();
      hideList();
      return;
    }
    timer = setTimeout(fetchSuggestions, debounceMs);
  }

  function onKeyDown(ev) {
    if (listEl.hidden || itemLinks.length === 0) return;
    if (ev.key === "ArrowDown") {
      ev.preventDefault();
      setActive(activeIndex + 1);
    } else if (ev.key === "ArrowUp") {
      ev.preventDefault();
      setActive(activeIndex <= 0 ? itemLinks.length - 1 : activeIndex - 1);
    } else if (ev.key === "Escape") {
      ev.preventDefault();
      hideList();
    } else if (ev.key === "Enter" && activeIndex >= 0 && itemLinks[activeIndex]) {
      ev.preventDefault();
      itemLinks[activeIndex].click();
    }
  }

  function onDocClick(ev) {
    if (fieldEl && ev.target && fieldEl.contains(ev.target)) return;
    hideList();
  }

  input.addEventListener("input", onInput);
  input.addEventListener("keydown", onKeyDown);
  const doc = input.ownerDocument ?? (typeof document !== "undefined" ? document : null);
  doc?.addEventListener("click", onDocClick);

  return {
    fetchSuggestions,
    hideList,
    destroy() {
      if (timer) clearTimeout(timer);
      if (controller) controller.abort();
      input.removeEventListener("input", onInput);
      input.removeEventListener("keydown", onKeyDown);
      doc?.removeEventListener("click", onDocClick);
    },
  };
}

if (typeof window !== "undefined" && typeof document !== "undefined") {
  initSearchSuggest();
}
