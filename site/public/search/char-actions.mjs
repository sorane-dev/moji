/**
 * Progressive-enhancement actions for moji character detail & search pages:
 * - One-click copy for character text, codepoints, UTF-8/UTF-16/HTML entities
 * - Glyph typeface switcher (Bunsen Mincho / Bunsen Gothic / system font)
 * Strictly CSP compliant (no inline scripts or inline styles).
 */

import { loadBunsenGlyphs } from "./bunsen-font.mjs";

const ALLOWED_FONTS = new Set(["mincho", "gothic", "system"]);

export function applyGlyphFont(style, root = globalThis.document?.documentElement) {
  const normalized = ALLOWED_FONTS.has(style) ? style : "mincho";
  if (root?.setAttribute) {
    root.setAttribute("data-glyph-font", normalized);
  }
  return normalized;
}

export function initCharActions(doc = globalThis.document, options = {}) {
  if (!doc || typeof doc.querySelectorAll !== "function") return;
  const clipboard = options.clipboard ?? globalThis.navigator?.clipboard;
  const loadGlyphs = options.loadBunsenGlyphs ?? loadBunsenGlyphs;

  for (const btn of doc.querySelectorAll("[data-copy-text]")) {
    btn.addEventListener("click", async () => {
      const text = btn.getAttribute("data-copy-text") ?? "";
      if (!text) return;
      const original = btn.getAttribute("data-copy-label") || btn.textContent || "コピー";
      btn.setAttribute("data-copy-label", original);
      try {
        if (clipboard && typeof clipboard.writeText === "function") {
          await clipboard.writeText(text);
          btn.textContent = "コピー済み";
          btn.classList.add("is-copied");
          setTimeout(() => {
            btn.textContent = original;
            btn.classList.remove("is-copied");
          }, 1400);
        }
      } catch {
        btn.textContent = "失敗";
        setTimeout(() => {
          btn.textContent = original;
        }, 1400);
      }
    });
  }

  if (doc.querySelectorAll(".font-sample-gothic").length > 0) {
    void loadGlyphs(doc, { style: "gothic" });
  }

  const fontButtons = [...doc.querySelectorAll("[data-glyph-font-btn]")];
  if (fontButtons.length > 0) {
    const selectFont = (style) => {
      const normalized = applyGlyphFont(style, doc.documentElement);
      for (const b of fontButtons) {
        const active = b.getAttribute("data-glyph-font-btn") === normalized;
        b.setAttribute("aria-pressed", active ? "true" : "false");
        b.classList.toggle("is-active", active);
      }
      if (normalized === "gothic") {
        void loadGlyphs(doc, { style: "gothic" });
      } else if (normalized === "mincho") {
        void loadGlyphs(doc, { style: "mincho" });
      }
    };

    for (const btn of fontButtons) {
      btn.addEventListener("click", () => {
        selectFont(btn.getAttribute("data-glyph-font-btn") || "mincho");
      });
    }
  }
}

if (typeof window !== "undefined" && typeof document !== "undefined") {
  initCharActions(document);
}
