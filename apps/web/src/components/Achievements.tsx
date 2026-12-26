import { useEffect, useState, type CSSProperties } from "react";
import { fetchAchievements, type Achievement } from "../api";

/** Milestones across games against the AI and online. Worked out on the server from the games already played. */
export function Achievements({ index = 0 }: { index?: number }) {
  const [list, setList] = useState<Achievement[] | null>(null);
  useEffect(() => { fetchAchievements().then(setList).catch(() => setList([])); }, []);
  if (!list || list.length === 0) return null;
  const got = list.filter((a) => a.done).length;
  return (
    <section className="card wide reveal" style={{ "--i": index } as CSSProperties}>
      <div className="between"><h2>Achievements</h2><span className="chip">{got} of {list.length}</span></div>
      <ul className="badges">
        {list.map((a) => (
          <li key={a.id} className={a.done ? "done" : ""}>
            <span className="badge-dot" aria-hidden="true">{a.done ? "✓" : ""}</span>
            <span className="who"><b>{a.title}</b><small>{a.how}</small>
              {a.progress && <span className="meter" role="progressbar" aria-valuemin={0} aria-valuemax={a.progress[1]} aria-valuenow={a.progress[0]} aria-label={`${a.title} progress`}><i style={{ width: `${(100 * a.progress[0]) / a.progress[1]}%` }} /></span>}
            </span>
            <span className="sr-only">{a.done ? "Unlocked" : "Locked"}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
