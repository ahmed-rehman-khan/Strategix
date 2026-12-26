/** Chess pieces drawn for Strategix (simple silhouettes, so they look the same on every device). 45x45 units. */
const BASE = <rect x="11" y="34" width="23" height="5" rx="1.5" />;
const SHAPES: Record<number, JSX.Element> = {
  1: <><circle cx="22.5" cy="12" r="5.2" /><path d="M18.5 18h8l-1.5 3 3.5 12h-12l3.5-12z" />{BASE}</>,
  2: <><path d="M14 34c0-7 2.5-10.5 7-13.5-3 .3-5.2 1.3-7.2 3.2l-2.3-3.2c1.6-6 6.8-10.4 12.8-11.2l1.3-3.3 2.3 4c5.4 3 7.6 9.6 6.4 24z" /><circle className="detail" cx="18.5" cy="15" r="1.2" />{BASE}</>,
  3: <><circle cx="22.5" cy="6.8" r="2.5" /><path d="M22.5 9.5c5.2 4 8.2 8.4 6 13.3l-1.8 3.7h-8.4l-1.8-3.7c-2.2-4.9.8-9.3 6-13.3z" /><path className="detail" d="M22.5 14v6M19.5 17h6" /><path d="M17 26.5h11v2.8H17zM18.5 29.3h8l2 4.7h-12z" />{BASE}</>,
  4: <><path d="M13 9h4v3h3V9h5v3h3V9h4v7l-3 3v15H16V19l-3-3z" /><path className="detail" d="M16 19h13" />{BASE}</>,
  5: <><circle cx="11" cy="12" r="2" /><circle cx="16.8" cy="9" r="2" /><circle cx="22.5" cy="7" r="2" /><circle cx="28.2" cy="9" r="2" /><circle cx="34" cy="12" r="2" />
    <path d="M11 14l5 15h13l5-15-6 8-1.3-11-4.2 10.5L18.3 11 17 22z" /><path d="M15 29h15v5H15z" /><path className="detail" d="M16 29h13" />{BASE}</>,
  6: <><path d="M21 3.5h3v3h3v3h-3v3.5h-3V9.5h-3v-3h3z" /><path d="M13.5 18.5c0-4.5 4.3-6 9-2.6 4.7-3.4 9-1.9 9 2.6l-3 10.5h-12z" /><path d="M15 29h15v5H15z" /><path className="detail" d="M16 29h13" />{BASE}</>,
};

export function ChessPiece({ kind, white }: { kind: number; white: boolean }) {
  return <svg className={`pc ${white ? "w" : "b"}`} viewBox="0 0 45 45" aria-hidden="true">{SHAPES[kind]}</svg>;
}
