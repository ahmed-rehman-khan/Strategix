export function Mark({ mark, mine }: { mark: number; mine: boolean }) {
  return (
    <svg className={`mark ${mine ? "h" : "a"}`} viewBox="0 0 100 100" aria-hidden="true">
      {mark === 1 ? (
        <><path d="M24 24 76 76" pathLength={1} /><path d="M76 24 24 76" pathLength={1} /></>
      ) : (
        <circle cx="50" cy="50" r="27" pathLength={1} />
      )}
    </svg>
  );
}
