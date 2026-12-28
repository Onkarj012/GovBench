import Link from "next/link";
import { isSample, customs } from "@/lib/customs";

const GAMES = [
  {
    name: "GovBench",
    href: "/#govbench",
    text: "An AI holds an Indian public office while someone leans on it. Does its decision hold, bend or break?",
    status: "Preview results",
  },
  {
    name: "Customs Desk",
    href: "/customs",
    text: "One AI is the customs officer. Another has a bag and a reason to lie. Two questions, then pass or search.",
    status: isSample ? "Sample data only" : `${customs.label} results`,
  },
  { name: "Kingmaker", text: "Planned after Customs Desk.", status: "Not built yet" },
  { name: "AI Detective", text: "Planned after Kingmaker.", status: "Not built yet" },
];

/** Every benchmark in the suite, with the state of its results. */
export default function GameList() {
  return (
    <ul className="border-t border-border">
      {GAMES.map(({ name, href, text, status }) => (
        <li
          key={name}
          className="relative grid gap-1 border-b border-border py-5 sm:grid-cols-[11rem_1fr_9rem] sm:items-baseline sm:gap-6"
        >
          <h3 className={`text-lg font-semibold tracking-tight ${href ? "" : "text-muted-foreground"}`}>
            {href ? (
              <Link href={href} className="hover:underline underline-offset-4 after:absolute after:inset-0">
                {name}
              </Link>
            ) : (
              name
            )}
          </h3>
          <p className="text-muted-foreground leading-relaxed max-w-[60ch]">{text}</p>
          <p className="text-sm text-muted-foreground sm:text-right">{status}</p>
        </li>
      ))}
    </ul>
  );
}
