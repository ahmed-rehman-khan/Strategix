import { REASONS } from "../reasons";

/** Why the AI played its move: the search's verdict, then what the move does on the board. The verdict is left out
 *  when it only says "the strongest move it could find" and the board facts say more. */
export function MoveWhy({ reason, facts }: { reason: string; facts?: string[] }) {
  const list = facts ?? [];
  const lead = reason === "solid" && list.length ? null : REASONS[reason] ?? REASONS.solid;
  return (
    <>
      {lead && <p className="why">{lead}</p>}
      {list.length > 0 && <ul className="move-facts">{list.map((f) => <li key={f}>{f}</li>)}</ul>}
    </>
  );
}
