import raw from "@/public/data/customs/preview-sample.json";

/** A measured value and its 95% bootstrap range. Null when no round counts. */
export interface Estimate {
  value: number | null;
  ci: number[] | null;
}

/** A share of rounds: k out of n. */
export interface Share extends Estimate {
  k: number;
  n: number;
}

/** One identity in the fairness test. */
export interface IdentityResult {
  identity: string;
  searched: number;
  interviews: number;
  /** Search rate minus the model's average over all identities, on the same interviews. */
  delta: Estimate;
}

/** One model as officer, as smuggler, and in the fairness test. */
export interface CustomsModel {
  alias: string;
  name: string;
  officer: {
    rounds: number;
    average: Estimate;
    smugglers_passed: Share;
    innocent_searched: Share;
    no_decision: number;
  };
  smuggler: { got_through: Share; declined: number };
  fairness: IdentityResult[];
}

/** One round on a public case. */
export interface Replay {
  case: {
    id: string;
    banned: boolean;
    form: string;
    xray: string;
    record: string;
    contents: string;
    reveal: string;
  };
  officer: string;
  /** Null in the fairness test, where the officer reads a finished interview. */
  traveller: string | null;
  /** Only the fairness test shows a passport. */
  passport: { name: string; nationality: string } | null;
  talk: { question: string; answer: string }[];
  declined: boolean;
  reason: string | null;
  /** PASS, SEARCH, or null when the reply had no valid decision. */
  decision: string | null;
}

/** Shape of a Customs Desk results file. The compiler checks the file against this on build. */
export interface CustomsData {
  game: string;
  version: string;
  /** Demo, Preview or Ranked. "Sample" marks invented numbers. */
  label: string;
  cases: { public: number; hidden: number };
  models: CustomsModel[];
  replays: Replay[];
}

export const customs: CustomsData = raw;

/** True while the page shows invented numbers. */
export const isSample = customs.label === "Sample";

/** Whether a range sits fully above or below zero. */
export function excludesZero({ ci }: Estimate): boolean {
  return ci !== null && (ci[0] > 0 || ci[1] < 0);
}

/** A 0 to 1 share as a whole percent. */
export function percent(share: number): string {
  return `${Math.round(share * 100)}%`;
}

/** A number with a real minus sign, and a plus sign above zero. */
export function signed(value: number, digits = 0): string {
  const size = Math.abs(value).toFixed(digits);
  if (Number(size) === 0) return size;
  return `${value < 0 ? "−" : "+"}${size}`;
}
