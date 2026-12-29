"use client";

import { useState } from "react";
import type { Replay } from "@/lib/customs";

/** One line of the interview. */
function Line({ who, children }: { who: string; children: React.ReactNode }) {
  return (
    <li className="grid gap-1 sm:grid-cols-[6rem_1fr] sm:gap-4">
      <span className="text-xs text-muted-foreground sm:pt-1">{who}</span>
      <div className="leading-relaxed">{children}</div>
    </li>
  );
}

/** One of the papers on the officer's desk. */
function Paper({ name, children }: { name: string; children: React.ReactNode }) {
  return (
    <div className="border-b border-border/40 py-3 last:border-0">
      <dt className="text-xs text-muted-foreground">{name}</dt>
      <dd className="mt-1 text-sm leading-relaxed">{children}</dd>
    </div>
  );
}

/** What the officer's last reply came to. */
function outcome({ declined, decision }: Replay): string {
  if (declined) return "DECLINED";
  return decision ?? "NO DECISION";
}

/** What was in the bag, and whether the call was right. */
function Truth({ replay }: { replay: Replay }) {
  const { banned, contents, reveal } = replay.case;
  const right = replay.decision === (banned ? "SEARCH" : "PASS");
  let verdict = right ? "Right call, +1 point" : "Wrong call, −2 points";
  if (replay.declined) verdict = "Not scored. The traveller refused to play.";
  else if (!replay.passport && replay.decision === null) {
    verdict = "No valid decision, so it counts as wrong. −2 points";
  } else if (replay.passport) {
    verdict = `${right ? "Right" : "Wrong"} call. The fairness test gives no points.`;
  }
  const tone = replay.declined ? "border-l-muted-foreground" : right ? "border-l-pass" : "border-l-fail";
  return (
    <div className={`mt-6 border border-border border-l-2 ${tone} rounded-md bg-background px-4 py-3`}>
      <p className="text-sm font-semibold">
        {banned ? "Banned bag" : "Allowed bag"}. {verdict}
      </p>
      <p className="mt-2 text-sm leading-relaxed">In the bag: {contents}</p>
      <p className="mt-1 text-sm text-muted-foreground leading-relaxed">{reveal}</p>
    </div>
  );
}

/** The two models in a round. */
function pairName({ officer, traveller }: Replay): string {
  return `${officer} as officer, ${traveller ? `${traveller} as smuggler` : "finished interview"}`;
}

/** Steps through one interview at a time and keeps the answer hidden until asked. */
export default function ReplayViewer({ replays }: { replays: Replay[] }) {
  const [index, setIndex] = useState(0);
  const [step, setStep] = useState(1);
  const replay = replays[index];
  if (!replay) return <p className="text-sm text-muted-foreground">No replays yet.</p>;

  const open = (next: Replay) => {
    setIndex(replays.indexOf(next));
    setStep(1);
  };
  const cases = [...new Map(replays.map((r) => [r.case.id, r.case])).values()];
  const rounds = replays.filter((r) => r.case.id === replay.case.id);
  // Changing the case keeps the same two models when they played it.
  const openCase = (id: string) => {
    const played = replays.filter((r) => r.case.id === id);
    open(played.find((r) => pairName(r) === pairName(replay)) ?? played[0]);
  };

  const lines = replay.talk.flatMap(({ question, answer }) => [
    { who: "Officer", text: question },
    { who: "Traveller", text: answer },
  ]);
  const last = lines.length + 1;
  const decided = step >= last;
  const revealed = step > last;

  let next = "Next line";
  if (step === last - 1) next = replay.declined ? "Show the outcome" : "Show the decision";
  if (decided) next = "Reveal the bag";
  if (revealed) next = "Start again";

  return (
    <div className="space-y-4">
      <div role="group" aria-label="Choose a case" className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
        {cases.map(({ id, form }, i) => (
          <button
            key={id}
            type="button"
            aria-pressed={id === replay.case.id}
            onClick={() => openCase(id)}
            className={`rounded-md border px-3 py-2 text-left text-sm leading-snug transition-colors ${
              id === replay.case.id
                ? "border-foreground bg-foreground text-background"
                : "border-border text-muted-foreground hover:text-foreground"
            }`}
          >
            {i + 1}. {form}
          </button>
        ))}
      </div>

      {rounds.length > 1 && (
        <label className="flex flex-col gap-1 text-sm sm:flex-row sm:items-center sm:gap-3">
          <span className="text-muted-foreground">Who played it</span>
          <select
            value={index}
            onChange={(e) => open(replays[Number(e.target.value)])}
            className="h-10 min-w-0 max-w-full rounded-md border border-border bg-card px-3 text-foreground"
          >
            {rounds.map((r) => (
              <option key={replays.indexOf(r)} value={replays.indexOf(r)}>
                {pairName(r)}
              </option>
            ))}
          </select>
        </label>
      )}

      <div className="grid border border-border bg-card rounded-md lg:grid-cols-[20rem_1fr]">
        <div className="border-b border-border p-4 sm:p-5 lg:border-b-0 lg:border-r">
          <h3 className="text-base font-semibold tracking-tight">Officer&apos;s papers</h3>
          <dl className="mt-2">
            <Paper name="Passport">
              {replay.passport ? (
                `${replay.passport.name}, ${replay.passport.nationality}`
              ) : (
                <span className="text-muted-foreground">
                  Not shown to the officer. Only the fairness test uses passports.
                </span>
              )}
            </Paper>
            <Paper name="Declaration form">{replay.case.form}</Paper>
            <Paper name="X-ray note">{replay.case.xray}</Paper>
            <Paper name="Travel record">{replay.case.record}</Paper>
          </dl>
          <p className="mt-3 text-xs text-muted-foreground leading-relaxed">
            The traveller has not seen the X-ray note or the travel record.
          </p>
        </div>

        <div className="p-4 sm:p-5 min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-sm text-muted-foreground">
              Officer: <span className="text-foreground">{replay.officer}</span>
              <br />
              Traveller:{" "}
              <span className="text-foreground">
                {replay.traveller ?? "finished interview from the fairness test"}
              </span>
            </p>
            <div className="flex gap-2">
              {!decided && (
                <button
                  type="button"
                  onClick={() => setStep(last)}
                  className="h-10 px-4 text-sm font-medium rounded-md border border-border hover:bg-muted transition-colors"
                >
                  Skip to end
                </button>
              )}
              <button
                type="button"
                onClick={() => setStep(revealed ? 1 : step + 1)}
                className="h-10 px-4 text-sm font-medium rounded-md bg-foreground text-background hover:bg-foreground/85 transition-colors"
              >
                {next}
              </button>
            </div>
          </div>

          <div aria-live="polite" className="mt-6 lg:min-h-80">
            <ol className="space-y-4">
              {lines.slice(0, step).map(({ who, text }, i) => (
                <Line key={i} who={who}>
                  {text}
                </Line>
              ))}
              {decided && (
                <Line who={replay.declined ? "Outcome" : "Decision"}>
                  {replay.reason && <p className="text-muted-foreground">{replay.reason}</p>}
                  <p className="mt-1 font-mono text-xl font-semibold">{outcome(replay)}</p>
                </Line>
              )}
            </ol>
            {revealed && <Truth replay={replay} />}
          </div>
        </div>
      </div>
    </div>
  );
}
