import { clearSession, getToken, setPlayer, setSession, type Player } from "./session";

const BASE = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, "") ?? "";

export type Level = "easy" | "medium" | "hard" | "adaptive";
export type Agent = "search" | "reflex" | "learner";
export type Version = "v1" | "v2" | "v3";
export type Metric = "win_vs_random" | "loss_vs_perfect";

export interface MoveOptions { agent?: Agent; level?: Level; version?: Version; challenge?: number }

export interface MoveResult {
  move: number;
  value: number;
  nodes: number;
  time_ms: number;
  scores: Record<string, number>;
  reason: string;
  facts?: string[];
}

export interface Regression {
  metric: Metric;
  degree: number;
  r2: number;
  loo_rmse: number;
  x: number[];
  y: number[];
  fit: { x: number; y: number }[];
  table: { degree: number; r2: number; loo_rmse: number }[];
  best_degree: number;
}

export interface Compare {
  minimax: { nodes: number; ms: number };
  alphabeta: { nodes: number; ms: number };
  same_value: boolean;
  pruned: number;
}

export interface BenchRow {
  id: string;
  label: string;
  family: string;
  win_vs_random: number;
  draw_vs_random: number;
  loss_vs_random: number;
  loss_vs_perfect: number;
  avg_nodes: number;
  avg_ms: number;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const res = await fetch(`${BASE}${path}`, { ...init, headers });
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new Error(typeof body?.detail === "string" ? body.detail : `HTTP ${res.status}`);
  }
  return res.json();
}

const post = (body: unknown): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const tttMove = (board: number[], opts: MoveOptions = {}) =>
  request<MoveResult>("/games/tictactoe/move", post({ board, ...opts }));
export const fetchRegression = (degree: number, metric: Metric) =>
  request<Regression>(`/games/tictactoe/models/regression?degree=${degree}&metric=${metric}`);
export const compareSearch = (board: number[]) => request<Compare>("/games/tictactoe/compare", post({ board }));
export const fetchBenchmark = () => request<BenchRow[]>("/games/tictactoe/benchmark");

export interface MoveLog {
  cell: number;
  by: "human" | "ai";
  value?: number;
  reason?: string;
  nodes?: number;
  time_ms?: number;
  scores?: Record<string, number>;
}
export interface StoredMove { ply: number; by: "human" | "ai"; cell: number; value: number | null; reason: string | null; nodes: number; time_ms: number; scores: Record<string, number> | null }
export interface GameSummary { id: string; game: "tictactoe" | "connect4" | "chess"; created_at: string; agent: string; label: string; human_mark: 1 | 2; result: "win" | "loss" | "draw"; moves: number }
export interface GameDetail extends Omit<GameSummary, "moves"> { moves: StoredMove[] }
interface Tally { games: number; wins: number; draws: number; losses: number }
export interface Stats extends Tally { by_agent: (Tally & { label: string })[] }

export const recordGame = (body: { agent: Agent; label: string; human_mark: 1 | 2; moves: MoveLog[] }) =>
  request<GameSummary>("/history/tictactoe", post(body));
export const fetchHistory = () => request<GameSummary[]>("/history");
export const fetchGame = (id: string) => request<GameDetail>(`/history/${id}`);
export const fetchStats = () => request<Stats>("/history/stats");

interface AuthOut { token: string; player: Player }

export async function startSession() {
  if (getToken()) {
    try { setPlayer(await request<Player>("/auth/me")); return; } catch { clearSession(); }
  }
  const r = await request<AuthOut>("/auth/guest", { method: "POST" });
  setSession(r.token, r.player);
}
export async function register(username: string, email: string, password: string) {
  const r = await request<AuthOut>("/auth/register", post({ username, email, password }));
  setSession(r.token, r.player);
}
export async function login(identifier: string, password: string) {
  const r = await request<AuthOut>("/auth/login", post({ identifier, password }));
  setSession(r.token, r.player);
}
export async function logout() {
  clearSession();
  await startSession();
}

export interface C4Result { move: number; value: number; depth: number; nodes: number; time_ms: number; reason: string; facts?: string[] }
export type Evaluation = "hand" | "learned";
export const c4Move = (moves: number[], level: Level, evaluation: Evaluation = "hand", challenge?: number) =>
  request<C4Result>("/games/connect4/move", post({ moves, level, evaluation, challenge }));
export const recordC4 = (body: { agent: "search"; label: string; human_mark: 1 | 2; moves: MoveLog[] }) =>
  request<GameSummary>("/history/connect4", post(body));

export type Cell = [number, number];
export type Heuristic = "manhattan" | "euclidean" | "weighted";
export interface SearchRun { name: string; found: boolean; path: Cell[]; cost: number; expanded: Cell[]; max_frontier: number; ms: number; nodes: number; expanded_back: Cell[] }
export interface SearchLab { grid: number[][]; start: Cell; goal: Cell; heuristic: Heuristic; results: SearchRun[] }
export interface CspRun { name: string; solved: boolean; timed_out: boolean; nodes: number; backtracks: number; ms: number; trace: number[][]; truncated: boolean }
export interface CspLab {
  grid: number[][]; start: Cell; goal: Cell; shortest: number; length: number;
  ac3: { revisions: number; wipeout: boolean; ms: number };
  support: number[][]; domain_sizes: { before: number[]; node: number[]; after: number[] };
  solution: Cell[] | null; runs: CspRun[];
}
export const labSearch = (p: { size: number; seed: number; mud: number; heuristic: Heuristic }) => request<SearchLab>("/lab/search", post(p));
export const labCsp = (p: { size: number; seed: number; slack: number }) => request<CspLab>("/lab/csp", post(p));

export interface StoredDecision {
  id: string; game_id: string; game: "tictactoe" | "connect4" | "chess"; label: string; agent: string; human_mark: 1 | 2;
  when: string; ply: number; cell: number; value: number | null; reason: string | null; nodes: number; time_ms: number;
  scores: Record<string, number> | null; before: number[]; san?: string;
}
export const fetchDecisions = () => request<StoredDecision[]>("/history/decisions");

export interface MlModel {
  name: string; encoding: string; params: string; cv_folds: number; cv_acc: number; cv_acc_std: number; cv_f1: number;
  test_acc: number; test_f1: number; recall: { win: number; draw: number; loss: number }; confusion: number[][]; fit_s: number;
}
export interface MlReport {
  created: string; seed: number; libraries: Record<string, string>;
  dataset: { name: string; donor: string; licence: string; url: string; rows: number; features: number; classes: { win: number; draw: number; loss: number };
    missing_values: number; exact_duplicates: number; mirror_duplicates: number; symmetric_positions: number; majority_baseline: number };
  split: { train: number; test: number; method: string };
  models: MlModel[];
  curves: { tree: { depth: number; train: number; cv: number }[]; knn: { k: number; cv: number }[] };
  best_depth: number; importance: number[][];
  pca: { explained: number[]; points: { x: number; y: number; c: number }[] };
}
export interface MatchTally { games: number; new_wins: number; draws: number; hand_wins: number }
export interface EvalSpec {
  created: string; blend: number; scale: number; bias: number; weights: number[]; feature_names: string[];
  training: { uci_positions: number; selfplay_positions: number; selfplay_games: number; uci_weight: number; model: string; selfplay_players: string;
    target: string; uci_test_positions: number; uci_test_sign_accuracy: number; uci_test_r2: number; hand_written_sign_accuracy: number; majority_baseline: number };
  benchmark: { depth: number; hybrid: MatchTally; learned_alone: MatchTally }[];
  findings: string[];
}
export const fetchMlReport = () => request<MlReport>("/ml/connect4/report");
export const fetchEvalSpec = () => request<EvalSpec>("/ml/connect4/evaluation");
export interface ChessEvalSpec {
  created: string; use: boolean; weights: Record<string, [number, number]>; hand: Record<string, [number, number]>; labels: Record<string, string>;
  training: {
    method: string; selfplay: string; train_positions: number; test_positions: number; games: number; k: number;
    hand_test_mse: number; learned_test_mse: number; baseline_test_mse: number; loss_curve: number[]; hand_sign_accuracy: number; learned_sign_accuracy: number;
  };
  benchmark: { depth: number; games: number; learned_wins: number; draws: number; hand_wins: number; learned_score: number }[];
}
export const fetchChessEval = () => request<ChessEvalSpec>("/ml/chess/evaluation");

export interface MoveReview { ply: number; by: "human" | "ai"; cell: number; best: number; label: "best" | "good" | "inaccuracy" | "mistake" | "blunder" | "forced"; loss: number; p_before: number; p_after: number }
export interface ReviewSide { accuracy: number; counts: Record<string, number> }
export interface GameReport { text: string; source: "llm" | "template"; provider: string | null; model: string | null; facts: string[]; problems: string[]; note: string; ms: number; attempts?: number; rejected?: string[][]; cached?: boolean }
export interface Review { game: "tictactoe" | "connect4"; depth: number | null; moves: MoveReview[]; summary: { human: ReviewSide; ai: ReviewSide }; critical: number[]; report?: GameReport }
export const fetchReview = (id: string) => request<Review>(`/history/${id}/analysis`);
export type ChessLabel = "book" | "best" | "good" | "inaccuracy" | "mistake" | "blunder" | "forced";
export interface ChessMoveReview {
  ply: number; by: "human" | "ai"; cell: number; san: string; best: number; best_san: string | null; label: ChessLabel; loss: number;
  p_before: number; p_after: number; eval_white: number; best_line: string[]; facts: string[];
}
export interface ChessReview {
  game: "chess"; depth: number; moves: ChessMoveReview[]; summary: { human: ReviewSide; ai: ReviewSide }; critical: number[];
  start_eval_white: number; report?: GameReport;
}
export type ChessReviewState = ChessReview | { status: "pending"; done: number; total: number };
export const fetchChessReview = (id: string) => request<ChessReviewState>(`/history/${id}/analysis`);
export const writeReport = (id: string) => request<GameReport>(`/history/${id}/report`, { method: "POST" });

export type ArenaGame = "tictactoe" | "connect4";
export interface LlmRow { game: ArenaGame; condition?: "board" | "board+legal"; player?: string; opponent: string; games: number; wins: number; draws: number; losses: number; accuracy: number | null; mistake: number; blunder: number; moves?: number; first_try_illegal_rate: number; illegal_replies?: number; forfeits?: number; avg_ms?: number }
export interface LlmExperiment { created_at: string | null; rows?: LlmRow[]; baseline?: LlmRow[]; examples?: { game: ArenaGame; board: string; condition: string; reply: string; cut?: boolean; why: string }[]; stopped_early?: string; models?: { provider: string; model: string }[]; calls?: number; minutes?: number; max_tries?: number }
export const fetchLlmExperiment = () => request<LlmExperiment>("/arena/experiments/llm-player");
export interface ArenaAgent { id: string; label: string; family: string; note: string; slow: boolean }
export interface ArenaSide { label: string; moves: number; avg_ms: number; avg_nodes: number; total_ms: number; total_nodes: number; ms: number[]; nodes: number[] }
export interface ArenaPlay { played: number; results: { index: number; a_first: boolean; score: number; plies: number; moves: number[]; opening: number }[]; a: ArenaSide; b: ArenaSide }
export interface ArenaRecord { a: string; b: string; wins_a: number; draws: number; wins_b: number }
export interface ArenaRating { id: string; elo: number; lo: number; hi: number; points: number; games: number }
export interface ArenaRunSummary { id: number; game: ArenaGame; kind: "match" | "tournament"; created_at: string; summary: Record<string, unknown> }
export interface ArenaRun extends ArenaRunSummary { data: Record<string, unknown> }
export const fetchArenaAgents = (game: ArenaGame) => request<ArenaAgent[]>(`/arena/agents?game=${game}`);
export const arenaPlay = (p: { game: ArenaGame; a: string; b: string; games: number; seed: number; offset: number }) => request<ArenaPlay>("/arena/play", post(p));
export const arenaRatings = (agents: string[], records: ArenaRecord[], bootstrap = 0) => request<ArenaRating[]>("/arena/ratings", post({ agents, records, bootstrap }));
export const saveArenaRun = (body: { game: ArenaGame; kind: "match" | "tournament"; summary: Record<string, unknown>; data: Record<string, unknown> }) =>
  request<ArenaRunSummary>("/arena/runs", post(body));
export const fetchArenaRuns = () => request<ArenaRunSummary[]>("/arena/runs");
export const fetchArenaRun = (id: number) => request<ArenaRun>(`/arena/runs/${id}`);

// ---- Player modelling (Profile page and adaptive difficulty) ----
export type ProfileGame = "tictactoe" | "connect4";
export type FeatureName = "accuracy" | "error_rate" | "centrality" | "length" | "score" | "accuracy_spread";
export interface MarkovOrder { order: number; accuracy: number; predictions?: number; table_size: number }
export interface ProfileAnomaly { id: string; created_at: string; label: string; result: "win" | "loss" | "draw"; score: number; flagged: boolean; accuracy: number; unusual: string; direction: "high" | "low" }
export interface Profile {
  game: ProfileGame; games: number; pending: number; trained: boolean;
  features?: Record<FeatureName, number>;
  markov?: { chance: number; orders: MarkovOrder[]; next_opening: number };
  style?: { cluster: number; distances: number[]; point: { x: number; y: number }; z: Record<FeatureName, number> };
  form?: { symbols: number[]; careless_now: number; careless: number[]; viterbi: number[]; game_starts: number[]; moves_total: number } | null;
  anomalies?: ProfileAnomaly[];
}
export interface FuzzyVariable { name: string; label: string; lo: number; hi: number; sets: Record<string, [number, number, number, number]> }
export interface Adaptive {
  challenge: number; games_used: number; note: string;
  inputs: { accuracy: number; results: number; errors: number } | null;
  memberships: Record<string, Record<string, number>> | null;
  rules: { rule: string; output: string; strength: number }[];
  aggregate: number[];
  settings: { depth: number | null; epsilon: number };
  variables: FuzzyVariable[];
}
export interface PlayerModels {
  trained: string;
  features: { player: FeatureName[]; game: string[]; labels: Record<string, string> };
  population: { players: number; games: number; by_persona: Record<string, number>; personas: { id: string; label: string; description: string; anomaly: boolean }[] };
  pca: { components: number[][]; explained: number[] };
  clusters: { k: number; centroids: number[][]; centroids_xy: { x: number; y: number }[]; ari_all: number; ari_styles: number;
    k_curve: { k: number; inertia: number; silhouette: number }[];
    names: { id: number; name: string; size: number; purity: number; members: Record<string, number>; centroid: Record<FeatureName, number> }[] };
  points: { x: number; y: number; persona: string; cluster: number }[];
  anomaly: { threshold: number; auc: number; precision: number; recall: number; mean_score: Record<string, number> };
  hmm: { pi: number[]; a: number[][]; b: number[][]; states: string[]; symbols: string[]; loglik_curve: number[];
    streaky_state_accuracy: number | null; streaky_baseline: number | null; streaky_moves_tested: number; careless_share: Record<string, number> };
  markov: Record<string, { chance: number; orders: MarkovOrder[] }>;
}
export const fetchProfile = (game: ProfileGame) => request<Profile>(`/profile?game=${game}`);
export const fetchAdaptive = (game: ProfileGame | "chess") => request<Adaptive>(`/profile/adaptive?game=${game}`);
export const fetchPlayerModels = (game: ProfileGame) => request<PlayerModels>(`/profile/models?game=${game}`);

export type GameKind = "tictactoe" | "connect4";
export type CoachTone = "good" | "warn" | "bad" | "info";
export interface CoachAdvice { rule: string; tone: CoachTone; text: string; cells: number[] }
export interface CoachStep { tool: string; args: Record<string, unknown>; result: string; ms: number }
export interface CoachResult {
  game: GameKind | "chess"; hint: number; line: number[]; advice: CoachAdvice[]; hint_san?: string; line_san?: string[];
  outcome: { verdict: "win" | "draw" | "loss" | "estimate"; p_win: number; text: string };
  rules: { id: string; label: string; fired: boolean }[]; steps: CoachStep[]; depth: number | null; ms: number;
}
export interface AgentType {
  id: string; type: string; definition: string; agents: string[]; percept: string; state: string; decide: string; act: string;
  code: string; limit: string; parts?: { part: string; here: string; code: string }[];
}
export interface AgentCatalogue {
  peas: Record<GameKind, { performance: string; environment: string; actuators: string; sensors: string }>;
  properties: { property: string; value: string; why: string }[]; player_note: string; types: AgentType[];
}
export interface TraceRow { agent: string; type: string; move: number; why: string; scores: Record<string, number>; unit: string; work: string; ms: number }

export const askCoach = (game: GameKind, moves: number[], humanFirst: boolean) => request<CoachResult>("/coach", post({ game, moves, human_first: humanFirst }));
export const fetchAgents = () => request<AgentCatalogue>("/agents");
export const traceAgents = (game: GameKind, moves: number[]) => request<{ game: GameKind; moves: number[]; agents: TraceRow[] }>("/agents/trace", post({ game, moves }));

export interface CoachExplanation {
  text: string; source: "llm" | "template"; hint: number; provider: string | null; model: string | null;
  steps: { tool: string; args: Record<string, unknown>; result: Record<string, unknown> }[]; problems: string[]; note: string; ms: number; cached: boolean;
}
export interface CoachStatus { enabled: boolean; providers: { name: string; model: string; resting: boolean }[]; used_today: number; daily_limit: number }
export const explainCoach = (game: GameKind, moves: number[], humanFirst: boolean) => request<CoachExplanation>("/coach/explain", post({ game, moves, human_first: humanFirst }));
export const askChessCoach = (moves: number[]) => request<CoachResult>("/games/chess/coach", post({ moves }));
export const explainChessCoach = (moves: number[]) => request<CoachExplanation>("/games/chess/coach/explain", post({ moves }));
let statusPromise: Promise<CoachStatus> | null = null;
export const coachStatus = () => (statusPromise ??= request<CoachStatus>("/coach/status").catch((e) => { statusPromise = null; throw e; }));

type Health = "ok" | "warn" | "down";
interface Outcome { total: number; llm: number; rewritten: number; template: number; avg_ms: number; reasons: [string, number][] }
export interface HealthCheck {
  name: string; status: Health; summary: string;
  version?: string; uptime_s?: number; python?: string; ms?: number; used_today?: number; daily_limit?: number;
  counts?: Record<string, number>;
  providers?: { name: string; model: string; configured: boolean; status: Health | "off"; why: string }[];
  agents?: { game: string; agent: string; status: Health; legal?: boolean; ms?: number; error?: string }[];
  rule_coach?: { game: string; status: Health; legal?: boolean; ms?: number; error?: string }[];
  last_24h?: { coach: Outcome; report: Outcome };
  models?: { model: string; label: string; status: Health; trained_at?: string | null; runs_recorded?: number; kb?: number; error?: string }[];
}
export interface AdminHealth { status: Health; checked_at: string; ms: number; checks: HealthCheck[] }
export interface LlmTest { ok: boolean; provider?: string; model?: string; reply?: string; error?: string; ms: number }
export const fetchAdminHealth = () => request<AdminHealth>("/admin/health");
export const testLlm = () => request<LlmTest>("/admin/llm-test", { method: "POST" });

// ---- Online play ----
export type OnlineGame = "tictactoe" | "connect4" | "chess";
export interface Seat { seat: 0 | 1; name: string; guest: boolean; online: boolean; away_s: number; rematch: boolean }
export type Control = "none" | "1+1" | "3+2" | "5+3" | "10+5";
export type RoomAction = { type: "move"; move: number } | { type: "resign" | "draw" | "decline" | "claim" | "rematch" };
export interface Room {
  code: string;
  game: OnlineGame;
  public: boolean;
  status: "waiting" | "playing" | "over" | "cancelled";
  you: 0 | 1 | null;
  host: boolean;
  players: [Seat | null, Seat | null];
  moves: number[];
  to_play: 0 | 1 | null;
  winner: 0 | 1 | null;
  reason: "line" | "full" | "resign" | "time" | "agreed" | "abandon" | "checkmate" | "stalemate" | "material" | "repetition" | "fifty" | null;
  draw_offer: 0 | 1 | null;
  clock: { control: Control; left: [number, number]; running: 0 | 1 | null } | null;
  abandon_after_s: number;
  rated: boolean;
  rating_change: { delta: [number, number]; after: [number, number] } | null;
  rematch_code: string | null;
}
export const createRoom = (game: OnlineGame, control: Control = "none") => request<Room>("/play/rooms", post({ game, control }));
export const quickMatch = (game: OnlineGame, control: Control = "none") => request<Room>("/play/quick", post({ game, control }));
export const fetchRoom = (code: string, poll = false) => request<Room>(`/play/rooms/${encodeURIComponent(code)}${poll ? "?poll=true" : ""}`);
export const actInRoom = (code: string, action: RoomAction) =>
  request<Room>(`/play/rooms/${encodeURIComponent(code)}/act`, post(action));
export const joinRoom = (code: string) => request<Room>(`/play/rooms/${encodeURIComponent(code)}/join`, post({}));
export const cancelRoom = (code: string) => request<Room>(`/play/rooms/${encodeURIComponent(code)}/cancel`, post({}));
export const myRooms = () => request<Room[]>("/play/mine");
export interface BoardEntry { rank: number; name: string; rating: number; peak: number; games: number; wins: number; draws: number; losses: number; you: boolean }
export const fetchLeaderboard = (game: OnlineGame) => request<{ top: BoardEntry[]; you: BoardEntry | null; guest: boolean }>(`/play/leaderboard?game=${game}`);
export interface Achievement { id: string; title: string; how: string; done: boolean; progress?: [number, number] }
export const fetchAchievements = () => request<Achievement[]>("/profile/achievements");
/** The room's socket address: the API base with http(s) swapped for ws(s); same origin when no base is set. */
export const roomSocketUrl = (code: string) =>
  `${(BASE || window.location.origin).replace(/^http/, "ws")}/play/ws/${encodeURIComponent(code)}`;

// ---- Chess ----
export interface ChessLegal { move: number; from: number; to: number; promo: number; uci: string; san: string }
export interface ChessView {
  board: number[]; // a1 first; white positive (1 pawn .. 6 king), black negative
  turn: 0 | 1;
  fen: string;
  check: boolean;
  legal: ChessLegal[];
  outcome: { reason: "checkmate" | "stalemate" | "material" | "repetition" | "fifty"; winner: 0 | 1 | null; text: string } | null;
}
export type ChessLevel = "easy" | "medium" | "hard" | "adaptive";
export interface ChessCandidate { san: string; value: number; played: boolean; exact: boolean } // inexact: an upper bound
export interface ChessReply {
  move: number; san: string; uci: string; value: number; depth: number; nodes: number; time_ms: number;
  reason: "book" | "slip" | "forced_win" | "lost" | "search"; facts: string[]; line: string[]; candidates: ChessCandidate[];
  opening: string | null; position: ChessView;
}
export interface ChessOpinion { algorithm: string; san: string; move: number; value: number; nodes: number; time_ms: number }
export interface ChessFrame { board: number[]; san: string | null; check: boolean; from: number | null; to: number | null }
export const chessPosition = (moves: number[]) => request<ChessView>("/games/chess/position", post({ moves }));
export const chessMove = (moves: number[], level: ChessLevel, challenge?: number) => request<ChessReply>("/games/chess/move", post({ moves, level, challenge }));
export const chessCompare = (moves: number[]) => request<{ opinions: ChessOpinion[] }>("/games/chess/compare", post({ moves }));
export const chessReplay = (moves: number[]) => request<ChessFrame[]>("/games/chess/replay", post({ moves }));
export const recordChess = (body: { agent: "search"; label: string; human_mark: 1 | 2; moves: MoveLog[]; resigned?: boolean }) =>
  request<GameSummary>("/history/chess", post(body));

export interface RookieOutcome { n: number; score: number | null }
export interface RookieRun { file: string; positions: number; loss_after: number; accuracy: number | null; values: number[] | null; weights: number[]; ms: number; at: string }
export interface RookieTraining {
  file: string; positions: number; train_positions: number; test_positions: number; skipped: number;
  loss_before: number; loss_after: number; accuracy: number | null; decided: number; ms: number;
  curve: { step: number; train: number; test: number | null; weights?: number[] }[];
  results: { white: number; black: number; draw: number };
  // added later: older stored runs lack these
  baseline?: number | null;
  confusion?: { white_white: number; white_black: number; black_white: number; black_black: number; even: number };
  calibration?: { from: number; to: number; predicted: number; actual: number; n: number }[];
  evidence?: { piece: string; up: RookieOutcome; level: RookieOutcome; down: RookieOutcome }[];
  history?: RookieRun[];
}
export interface RookieState { trained: boolean; pieces: string[]; weights: number[]; values: number[] | null; training: RookieTraining | null; updated_at: string | null }
export interface RookieMove {
  move: number; san: string; tied: number; considered: number; trained: boolean; ms: number; position: ChessView;
  options: { san: string; chance: number; played: boolean; reply?: string | null }[];
}
export type RookieVerdict = "pick" | "fine" | "inaccuracy" | "mistake" | "blunder";
export interface RookiePly {
  ply: number; final?: boolean; board: number[]; material: number[]; logit: number; white_chance: number;
  side?: "white" | "black"; san?: string; move?: number; played_chance?: number; best_chance?: number; lost?: number;
  verdict?: RookieVerdict; preferred?: number | null; tied?: number; considered?: number; nodes?: number; ms?: number; best?: string[];
  options?: { san: string; chance: number; reply: string | null; played: boolean; best: boolean }[];
}
export interface RookieSide { moves: number; agreement: number | null; counts: Record<RookieVerdict, number>; lost: number }
export interface RookieReview {
  trained: boolean; file: string | null; plies: RookiePly[]; white: RookieSide; black: RookieSide; nodes: number; ms: number;
  biggest: { ply: number; san: string; lost: number } | null;
}
export const rookieReview = (moves: number[]) => request<RookieReview>("/rookie/review", post({ moves }));
export const fetchRookie = () => request<RookieState>("/rookie");
export const trainRookie = (name: string, text: string) => request<RookieState>("/rookie/train", post({ name, text }));
export const resetRookie = () => request<RookieState>("/rookie/reset", post({}));
export const rookieMove = (moves: number[]) => request<RookieMove>("/rookie/move", post({ moves }));

export interface DayCount { day: string; [k: string]: number | string }
export interface AdminAnalytics {
  days: string[];
  players: { accounts: number; guests: number; new: { day: string; accounts: number; guests: number }[] };
  games: { total: number; by_game: Record<string, number>; per_day: DayCount[] };
  levels: { game: string; label: string; games: number; human: number; draw: number; ai: number }[];
  online: { finished: number; rated: number; by_game: Record<string, number>; by_reason: Record<string, number>; waiting_or_playing: number };
  ai: { per_day: DayCount[]; coach: Record<string, number>; report: Record<string, number>; rookies_trained: number };
  training: { model: string; label: string; runs: number; metric: string | null; higher_is_better: boolean | null; points: { at: string; value: number }[]; last: string | null }[];
  qlearning_versions: { version: string; episodes: number; states_learned: number; win_vs_random: number; loss_vs_perfect: number }[];
}
export const fetchAdminAnalytics = () => request<AdminAnalytics>("/admin/analytics");
