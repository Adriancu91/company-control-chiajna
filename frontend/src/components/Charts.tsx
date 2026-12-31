/** Small charts drawn as plain SVG: no library, no network. */

/** The colours of the slices, in order; the same colour marks the bar of that category. */
export const SLICES = ["#3b82f6", "#22d3ee", "#2c5ea8", "#178aa0", "#8ea2bd", "#6366f1"];
export const sliceColor = (i: number) => SLICES[Math.min(i, SLICES.length - 1)];

export function Sparkline({ values, labels, label }: { values: number[]; labels: string[]; label: string }) {
  if (values.length < 2) return null;
  const w = 318, h = 64, pad = 5;
  const lo = Math.min(...values), hi = Math.max(...values);
  const x = (i: number) => pad + (i * (w - 2 * pad)) / (values.length - 1);
  const y = (v: number) => (hi === lo ? h / 2 : h - pad - ((v - lo) / (hi - lo)) * (h - 2 * pad));
  const line = values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join(" ");
  const end = values.length - 1;
  return (
    <div className="spark">
      <svg viewBox={`0 0 ${w} ${h}`} role="img" aria-label={label}>
        <defs><linearGradient id="spark-fill" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#22d3ee" stopOpacity=".35" /><stop offset="1" stopColor="#22d3ee" stopOpacity="0" />
        </linearGradient></defs>
        <path d={`${line} L${x(end)} ${h} L${x(0)} ${h} Z`} fill="url(#spark-fill)" />
        <path d={line} className="spark-line" pathLength={1} />
        <circle cx={x(end)} cy={y(values[end])} r="4" fill="#22d3ee" />
      </svg>
      <div className="spark-days" aria-hidden>{labels.map((l, i) => <span key={i}>{l}</span>)}</div>
    </div>
  );
}

export function Donut({ items, center, sub }: { items: { name: string; value: number }[]; center: string; sub: string }) {
  const total = items.reduce((s, x) => s + x.value, 0);
  if (total <= 0) return null;
  // the ring shows at most six slices; the small ones are added together in the last
  const r = 62, c = 2 * Math.PI * r;
  const arcs: { share: number; start: number }[] = [];
  let start = 0;
  for (const x of items) { const share = x.value / total; arcs.push({ share, start }); start += share; }
  return (
    <div className="donut">
      <div className="donut-ring">
        <svg viewBox="0 0 160 160" aria-hidden>
          {arcs.map((a, i) => (
            <circle key={i} cx="80" cy="80" r={r} fill="none" stroke={sliceColor(i)} strokeWidth="20"
              strokeDasharray={`${Math.max(a.share * c - (items.length > 1 ? 2.5 : 0), 0.5)} ${c}`} strokeDashoffset={-a.start * c} transform="rotate(-90 80 80)" />
          ))}
        </svg>
        <div className="donut-mid"><b>{center}</b><span>{sub}</span></div>
      </div>
      <ul>{items.map((x, i) => (
        <li key={i}><i style={{ background: sliceColor(i) }} /><span>{x.name}</span><b>{Math.round((x.value / total) * 100)}%</b></li>
      ))}</ul>
    </div>
  );
}
