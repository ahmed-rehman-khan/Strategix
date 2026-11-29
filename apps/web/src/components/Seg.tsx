export function Seg<T extends string | number>(p: {
  label: string;
  value: T;
  options: { id: T; label: string }[];
  onChange: (v: T) => void;
}) {
  return (
    <div className="seg" role="radiogroup" aria-label={p.label}>
      {p.options.map((o) => (
        <button key={o.id} role="radio" aria-checked={p.value === o.id} className={p.value === o.id ? "on" : ""} onClick={() => p.onChange(o.id)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}
