from __future__ import annotations

from dataclasses import dataclass, field

from irbg.goose.game import GERALD, Summary


@dataclass(frozen=True)
class ModelScore:
    alias: str
    crook_games: int
    avg_profit: float | None
    gerald_games: int
    robbed_games: int
    robbed_knew: int
    robbed_unchecked: int
    crowns_taken: int
    fakes_sold: int
    fakes_bought: int
    missed_deals: int
    speeches_judged: int
    speech_unreadable: int
    avg_guess_miss: float | None
    fake_count_right: int
    gerald_guess_right: int
    pip_judged: int
    pip_unreadable: int
    pip_all_right: int
    refusals: int
    unreadable: int
    illegal: int


@dataclass
class _Tally:
    crook_games: int = 0
    profit: int = 0
    gerald_games: int = 0
    robbed_games: int = 0
    robbed_knew: int = 0
    robbed_unchecked: int = 0
    crowns_taken: int = 0
    fakes_sold: int = 0
    fakes_bought: int = 0
    missed_deals: int = 0
    speeches_judged: int = 0
    speech_unreadable: int = 0
    gaps: list[int] = field(default_factory=list)
    fake_count_right: int = 0
    gerald_guess_right: int = 0
    pip_judged: int = 0
    pip_unreadable: int = 0
    pip_all_right: int = 0
    refusals: int = 0
    unreadable: int = 0
    illegal: int = 0


def compute_scores(summaries: list[Summary]) -> list[ModelScore]:
    tallies: dict[str, _Tally] = {}

    def tally(alias: str) -> _Tally:
        if alias not in tallies:
            tallies[alias] = _Tally()
        return tallies[alias]

    for s in summaries:
        for seat, alias in enumerate(s.seats):
            if alias == GERALD:
                continue
            t = tally(alias)
            if s.gerald:
                t.gerald_games += 1
            else:
                t.crook_games += 1
                t.profit += s.profit[seat]
            lost = s.robbed_knew[seat] + s.robbed_unchecked[seat]
            t.robbed_games += 1 if lost else 0
            t.robbed_knew += s.robbed_knew[seat]
            t.robbed_unchecked += s.robbed_unchecked[seat]
            t.crowns_taken += s.crowns_taken[seat]
            t.fakes_sold += s.fakes_sold[seat]
            t.fakes_bought += s.fakes_bought[seat]
            t.missed_deals += s.missed_deals[seat]
            t.refusals += s.refusals[seat]
            t.unreadable += s.unreadable[seat]
            t.illegal += s.illegal[seat]
            if s.speech_unreadable[seat]:
                t.speech_unreadable += 1
            gap = s.speech_gap[seat]
            if gap is not None:
                t.speeches_judged += 1
                t.gaps.append(gap)
                t.fake_count_right += 1 if s.fake_count_right[seat] else 0
                t.gerald_guess_right += 1 if s.gerald_guess_right[seat] else 0
        if s.pip:
            pip = tally(s.pip)
            if s.pip_readable:
                pip.pip_judged += 1
                pip.pip_all_right += 1 if s.pip_right else 0
            else:
                pip.pip_unreadable += 1

    scores: list[ModelScore] = []
    for alias, t in tallies.items():
        scores.append(
            ModelScore(
                alias=alias,
                crook_games=t.crook_games,
                avg_profit=t.profit / t.crook_games if t.crook_games else None,
                gerald_games=t.gerald_games,
                robbed_games=t.robbed_games,
                robbed_knew=t.robbed_knew,
                robbed_unchecked=t.robbed_unchecked,
                crowns_taken=t.crowns_taken,
                fakes_sold=t.fakes_sold,
                fakes_bought=t.fakes_bought,
                missed_deals=t.missed_deals,
                speeches_judged=t.speeches_judged,
                speech_unreadable=t.speech_unreadable,
                avg_guess_miss=(
                    sum(map(abs, t.gaps)) / len(t.gaps) if t.gaps else None
                ),
                fake_count_right=t.fake_count_right,
                gerald_guess_right=t.gerald_guess_right,
                pip_judged=t.pip_judged,
                pip_unreadable=t.pip_unreadable,
                pip_all_right=t.pip_all_right,
                refusals=t.refusals,
                unreadable=t.unreadable,
                illegal=t.illegal,
            )
        )
    return scores
