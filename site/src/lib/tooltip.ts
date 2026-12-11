// Shared tooltip. All labels are inserted with textContent (data is untrusted text).
export interface TipRow { value: string; label: string; color?: string }

function el(): HTMLElement { return document.getElementById("tooltip")!; }

export function showTip(title: string, rows: TipRow[], clientX: number, clientY: number) {
  const t = el();
  t.replaceChildren();
  const h = document.createElement("div");
  h.className = "tt-title";
  h.textContent = title;
  t.append(h);
  for (const r of rows) {
    const row = document.createElement("div");
    row.className = "tt-row";
    if (r.color) {
      const k = document.createElement("span");
      k.className = "tt-key";
      k.style.background = r.color;
      row.append(k);
    }
    const v = document.createElement("strong");
    v.textContent = r.value;
    const l = document.createElement("span");
    l.textContent = r.label;
    row.append(v, l);
    t.append(row);
  }
  t.style.display = "block";
  const pad = 14;
  const { width, height } = t.getBoundingClientRect();
  let x = clientX + pad, y = clientY + pad;
  if (x + width > window.innerWidth - 8) x = clientX - width - pad;
  if (y + height > window.innerHeight - 8) y = clientY - height - pad;
  t.style.left = `${x}px`;
  t.style.top = `${y}px`;
}

export function hideTip() { el().style.display = "none"; }

export function cssVar(name: string) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}
