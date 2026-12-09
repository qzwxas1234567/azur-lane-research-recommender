
"""Compute research priorities and convert them to an ALAS filter."""
from dataclasses import asdict, dataclass
from datetime import date, timedelta
import csv
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"


def load_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


LEGACY = load_json(DATA / "legacy.json")
PROJECT_DATA = load_json(DATA / "projects.json")
DEVELOPMENT = load_json(DATA / "development.json")
SEASONS = {int(number): data for number, data in load_json(DATA / "seasons.json").items()}
LATEST_SEASON = max(SEASONS)
PROJECTS = {number: tuple(p for p in PROJECT_DATA["projects"] if p["series"] == number) for number in SEASONS}
SHIPS = tuple(SEASONS[LATEST_SEASON]["ships"])
SHIP_IDS = tuple(ship["id"] for ship in SHIPS)
TARGET_BY_UPSTREAM = {ship["upstream"]: ship for data in SEASONS.values() for ship in data["ships"]}
PR_IDS = tuple(ship["id"] for ship in SHIPS if ship["rarity"] == "pr")
DR_IDS = tuple(ship["id"] for ship in SHIPS if ship["rarity"] == "dr")
TARGETS = (*SHIP_IDS, "gear", "mind")
GEAR = {**DEVELOPMENT["rainbow_gear"], **SEASONS[LATEST_SEASON]["gear"]}
LEVEL_30, FATE = "30等", "天運"
CATEGORIES = dict(B="資料收集", C="基礎研究", D="定向研發", E="試驗品募集",
                  G="資金募集", H="魔方解析", Q="艦裝解析", T="研究委託")
# ALAS's built-in fallback order, used when the rules must be limited by series.
FALLBACK_RULES = {
    "shortest": "0.5 1 1.5 2 2.5 3 4 5 6 8 10 12".split(),
    "cheapest": "Q1 Q2 T3 T4 Q4 C6 T6 C8 C12 G1.5 D2.5 G2.5 D5 Q0.5 G4 D8 H1 H2 H0.5 D0.5 H4".split(),
}


def ship_goals(rarity, season=LATEST_SEASON):
    level_30 = DEVELOPMENT[rarity][30]
    fate = DEVELOPMENT["fate_simulation"][rarity]
    catchup = fate["directed_catchup"] if rarity == "dr" else fate["directed_catchup"] // sum(
        ship["rarity"] == "pr" for ship in SEASONS[season]["ships"])
    return {LEVEL_30: level_30, FATE: level_30 + fate["additional"] - catchup - fate["completion_plan"]}


SHIP_GOALS = {rarity: ship_goals(rarity) for rarity in DEVELOPMENT["fate_simulation"]}


def ship_goal_selection(rarity, total, season=LATEST_SEASON):
    return LEVEL_30 if total <= ship_goals(rarity, season)[LEVEL_30] else FATE


@dataclass(frozen=True)
class Settings:
    coins: float = 0
    cubes: float = 0
    mind: float = 0
    casual: float = 0
    dr_to_pr: float = 1e16
    gear_to_dr: float = 100
    cutoff: int = 14
    max_hours: float = 12
    allow_coins: bool = True
    allow_cubes: bool = True
    allow_parts: bool = True
    allow_scrap: bool = True
    use_deficits: bool = True
    fallback: str = ""

    def __post_init__(self):
        for name in ("coins", "cubes", "mind", "casual", "dr_to_pr", "gear_to_dr", "max_hours"):
            n = getattr(self, name)
            if not math.isfinite(n) or n < 0:
                raise ValueError(f"{name} 必須是非負的有限數值。")
        if self.casual > 100:
            raise ValueError("低頻上線傾向請填 0 到 100。")
        if type(self.cutoff) is not int or self.cutoff < 1:
            raise ValueError("刷新排名門檻請填正整數。")
        if self.fallback not in ("", *FALLBACK_RULES):
            raise ValueError("保底只支援無、shortest、cheapest。")


@dataclass(frozen=True)
class ShipProgress:
    level: int
    blueprints: int
    goal: int

    def __post_init__(self):
        if not 0 <= self.level <= 30:
            raise ValueError("開發等級請填 0 到 30。")
        if min(self.blueprints, self.goal) < 0:
            raise ValueError("藍圖和目標張數請填非負整數。")


@dataclass(frozen=True)
class GearProgress:
    owned: int
    blueprints: int
    goal: int

    def __post_init__(self):
        if min(self.owned, self.blueprints, self.goal) < 0:
            raise ValueError("裝備與圖紙請填非負整數。")


@dataclass(frozen=True)
class Option:
    key: str
    label: str
    selector: str
    codes: tuple[str, ...]
    hours: float
    coins: int
    cubes: int
    parts: int
    weight: float
    targeted: bool
    reward: tuple[float, ...]
    offered: bool
    penalty: int = 1
    recipient: str | None = None


@dataclass(frozen=True)
class Ranked:
    rank: int
    option: Option
    score: float
    chosen: float


@dataclass(frozen=True)
class Estimate:
    name: str
    remaining: int
    daily: float
    needed_daily: float | None
    finish: date | None


@dataclass(frozen=True)
class Result:
    rows: tuple[Ranked, ...]
    filter_string: str
    estimates: tuple[Estimate, ...]
    score_reference: float
    score_after_refresh: float
    refresh_used: float
    refresh_failure: float
    daily_coins: float
    daily_cubes: float
    daily_parts: float
    daily_research: float
    daily_pr: float
    daily_dr: float
    daily_mind: float
    converged: bool


def default_profile(season=LATEST_SEASON):
    data = SEASONS[season]
    return {
        "settings": asdict(Settings()),
        "ships": {s["id"]: asdict(ShipProgress(0, 0, ship_goals(s["rarity"], season)[FATE])) for s in data["ships"]},
        "gear": asdict(GearProgress(0, 0, GEAR["default_goal"])) if data["gear"] else None,
        "deadline": "2027-07-07",
    }


def ship_deficit(rarity, progress):
    invested = DEVELOPMENT[rarity][progress.level]
    return max(0, progress.goal - invested - progress.blueprints)


def gear_deficit(progress):
    return max(0, (progress.goal - progress.owned) * GEAR["per_item"] - progress.blueprints)


def deficits(ships, gear, season=LATEST_SEASON):
    values = {ship["id"]: ship_deficit(ship["rarity"], ships[ship["id"]]) for ship in SEASONS[season]["ships"]}
    values["gear"] = gear_deficit(gear) if gear is not None and SEASONS[season]["gear"] else 0
    return values


def weight_scores(settings, season=LATEST_SEASON):
    basis = LEGACY["weights"]
    data = SEASONS[season]
    dr_ratio = settings.dr_to_pr if any(ship["rarity"] == "dr" for ship in data["ships"]) else 0
    gear_ratio = settings.gear_to_dr if data["gear"] else 0
    pr = (basis["pr"] * basis["normalization"]) / (1 + dr_ratio + gear_ratio / 5)
    dr = pr * dr_ratio
    return pr, dr, dr * gear_ratio, basis["mind"] * settings.mind / 100


def cost_score(option, settings):
    basis = LEGACY["weights"]
    return (option.hours * basis["hours"] * (100 - settings.casual) / 100
            + option.coins * basis["coins"] * settings.coins / 100
            + option.cubes * basis["cubes"] * settings.cubes / 100
            + basis["fixed_click"] * settings.casual)


def rewards(group, hours, recipient=None, *, season=LATEST_SEASON):
    table = LEGACY["projects"][group]["hourly"]
    data = SEASONS[season]
    ships = data["ships"]
    totals = {rarity: hours * table[rarity] for rarity in ("pr", "dr")}
    if recipient is None:
        counts = {rarity: sum(s["rarity"] == rarity for s in ships) for rarity in totals}
        ship_rewards = (totals[s["rarity"]] / counts[s["rarity"]] for s in ships)
    else:
        ship_rewards = (totals[s["rarity"]] if s["id"] == recipient else 0.0 for s in ships)
    return (*ship_rewards, hours * table["gear"] if data["gear"] else 0.0, hours * table["mind"])


def project_rule(project):
    kind, number, rarity = project["name"].split("-")
    hours = project["time"] / 3600
    hour = f"{hours:g}"
    prefix = f"S{project['series']}"
    if kind == "D":
        reward = next(x["name"][12:] for x in project["output"]
                      if x["name"].startswith(("Blueprint - ", "Blueprint – ")))
        ship = TARGET_BY_UPSTREAM[reward]
        return f"{ship['rarity']}{hour}", f"{prefix}-{ship['id']}-{hour}", ship["id"], ship["name"]
    if kind == "E":
        return f"e{number}", f"{prefix}-E-{number}", None, None
    if kind == "B":
        return f"b-{rarity.lower()}", "", None, None
    if kind == "T":
        return f"t{hour}", "", None, None
    return f"{kind.lower()}{hour}", f"{prefix}-{kind}{hour}", None, None


def known_cost(project):
    ledger = {r["name"]: r["amount"] for r in project["input"]}
    return ledger.get("Coins", 0), ledger.get("Wisdom Cube", 0), sum(
        amount for item, amount in ledger.items() if item.endswith(" Part"))


def allow_project(settings, kind, hours, coins, cubes, parts):
    return (kind not in ("B", "T") and (not settings.max_hours or hours <= settings.max_hours)
            and (settings.allow_coins or coins == 0) and (settings.allow_cubes or cubes == 0)
            and (settings.allow_parts or parts == 0) and (settings.allow_scrap or kind != "E"))


def build_options(settings, *, completed_ships=(), season=LATEST_SEASON):
    groups = {}
    ships = SEASONS[season]["ships"]
    for project in PROJECTS[season]:
        group, selector, ship, ship_name = project_rule(project)
        if group not in LEGACY["projects"]:
            continue
        groups.setdefault((group, selector), []).append((project, ship, ship_name))

    options = []
    for (group, selector), projects in groups.items():
        item, ship, ship_name = projects[0]
        kind = item["name"][0]
        hours = item["time"] / 3600
        coins, cubes, parts = known_cost(item)
        legacy = LEGACY["projects"][group]
        assert all(known_cost(p) == (coins, cubes, parts) and p["time"] == item["time"] for p, _, _ in projects)
        weight = legacy["spawn"]
        if ship:
            weight /= sum(group.startswith(s["rarity"]) for s in ships)
        label = f"{ship_name or CATEGORIES[kind]}｜{hours:g}h"
        if kind == "E":
            label += f"｜{item['name']}"
        offered = (allow_project(settings, kind, hours, coins, cubes, parts)
                   and (ship not in completed_ships or hours == 0.5))
        options.append(Option(group, label, selector, tuple(p["name"] for p, _, _ in projects), hours,
                              coins, cubes, parts, weight, kind == "D", rewards(group, hours, ship, season=season), offered,
                              recipient=ship))
    return options


def legacy_options():
    """Historical 29-row pool. Used to compare the published Excel formulas."""
    return [
        Option(k, row["category"], k, (), row["hours"], row["coins"], row["cubes"], 0, row["spawn"],
               k.startswith(("pr", "dr")), rewards(k, row["hours"]), True,
               LEGACY["refresh"]["legacy_b_t_penalty"] if k[0] in ("b", "t") else 1)
        for k, row in LEGACY["projects"].items()
    ]


def first_offer_probabilities(ordered, *, padded):
    # Excel starts the remaining weight at one. The workbook's historical table
    # has a small residual. Only the legacy reproduction uses that same padding.
    cfg = LEGACY["refresh"]
    remaining = 1.0 if padded else math.fsum(x.weight for x in ordered)
    no_higher = 1.0
    result = []
    for option in ordered:
        focus_rate = min(1.0, option.weight / remaining) if remaining > 1e-12 else 0.0
        other_rate = focus_rate / cfg["other_series_divisor"]
        if option.targeted:
            other_rate *= cfg["targeted_multiplier"]
        neither = (1 - focus_rate)**cfg["focus_slots"] * (1 - min(1.0, other_rate))**cfg["other_slots"]
        result.append(no_higher * (1 - neither))
        no_higher *= neither
        remaining -= option.weight
    return result


def mean_side(probability, figures):
    return math.fsum(figure * p for figure, p in zip(figures, probability))


def selection_mix(options, raw, ranks, cutoff):
    allowed = [(index, rank) for index, (option, rank) in enumerate(zip(options, ranks)) if option.offered]
    before = {index for index, rank in allowed if rank <= cutoff}
    after = {index for index, rank in allowed if rank > cutoff}
    accept = min(1.0, math.fsum(raw[i] for i in before))
    other = math.fsum(raw[i] for i in after)
    hours = mean_side(raw, [o.hours for o in options])
    attempts = LEGACY["refresh"]["focus_hours"] / hours if hours > 0 else 1.0
    refresh_used = 1 - accept**attempts if after else 0.0
    fail = min(1.0, max(0.0, 1 - accept - refresh_used * accept / attempts)) if after else 0.0
    mix = []
    for i, p in enumerate(raw):
        if i in before and accept > 0:
            mix.append(p / accept * (1 - fail))
        elif i in after and other > 0:
            mix.append(p / other * fail)
        else:
            mix.append(0.0)
    return mix, refresh_used, fail


def priority(options, settings, factors, *, remaining=None, historical=False, season=LATEST_SEASON):
    pr, dr, gear, mind = weight_scores(settings, season)
    values = tuple(dr if ship["rarity"] == "dr" else pr for ship in SEASONS[season]["ships"]) + (gear, mind)
    gain = {id(o): sum(m * v * f for m, v, f in zip(o.reward, values, factors)) for o in options}
    cost = {id(o): cost_score(o, settings) for o in options}
    gaps = {} if remaining is None else remaining
    groups = {}
    for option in options:
        groups.setdefault((option.offered, option.key), []).append(option)
    ratio = 0.0
    seen = set()
    converged = False
    for _ in range(60):
        score = {id(o): gain[id(o)] - ratio * cost[id(o)] * o.penalty / 100 for o in options}

        def by_priority(option):
            return not option.offered, -score[id(option)], -gaps.get(option.recipient, 0)

        ranked_groups = [sorted(group, key=by_priority) for group in groups.values()]
        ranked_groups.sort(key=lambda group: by_priority(group[0]))
        ordered = [option for group in ranked_groups for option in group]
        ranks = [rank for rank, group in enumerate(ranked_groups, 1) for _ in group]
        raw = first_offer_probabilities(ordered, padded=historical)
        gains = [gain[id(o)] for o in ordered]
        costs = [cost[id(o)] for o in ordered]
        denom = mean_side(raw, costs)
        new_ratio = mean_side(raw, gains) / denom * 100 if denom > 0 else 0.0
        cycle = tuple(id(o) for o in ordered)
        if abs(new_ratio - ratio) <= max(1e-8, abs(ratio) * 1e-9):
            converged = True
            break
        if cycle in seen:
            break
        seen.add(cycle)
        ratio = new_ratio
    mix, refresh, failure = selection_mix(ordered, raw, ranks, settings.cutoff)
    hours = mean_side(mix, [o.hours for o in ordered])
    per_day = LEGACY["refresh"]["focus_hours"] / hours if hours > 0 else 0.0
    rates = tuple(mean_side(mix, [o.reward[j] for o in ordered]) * per_day for j in range(len(values)))
    resources = tuple(mean_side(mix, [getattr(o, k) for o in ordered]) * per_day
                      for k in ("coins", "cubes", "parts"))
    denom = mean_side(mix, costs)
    adjusted = mean_side(mix, gains) / denom * 100 if denom > 0 else 0
    rows = tuple(Ranked(rank, o, score[id(o)], p) for rank, o, p in zip(ranks, ordered, mix) if o.offered)
    return rows, rates, resources, per_day, new_ratio, adjusted, refresh, failure, converged


def export_filter(rows, cutoff, fallback, *, other_seasons_only=False, season=LATEST_SEASON):
    if not rows:
        return ""
    before = dict.fromkeys(row.option.selector for row in rows if row.rank <= cutoff)
    after = dict.fromkeys(row.option.selector for row in rows if row.rank > cutoff)
    selectors = [*before, "reset", *(selector for selector in after if selector not in before)]
    if fallback:
        if other_seasons_only:
            selectors.extend(f"S{series}-{rule}" for rule in FALLBACK_RULES[fallback]
                             for series in SEASONS if series != season)
        else:
            selectors.append(fallback)
    return " > ".join(selectors)


def simulate(settings, ships, equipment, deadline, today=None, *, season=LATEST_SEASON):
    start = today or date.today()
    data = SEASONS[season]
    roster = data["ships"]
    remaining = deficits(ships, equipment, season)
    completed_ships = {ship["id"] for ship in roster if remaining[ship["id"]] == 0}
    baselines = {ship["id"]: ship_goals(ship["rarity"], season)[FATE] for ship in roster}
    baselines["gear"] = GEAR["default_goal"] * GEAR["per_item"]
    factors = tuple(remaining[sid] / baseline if settings.use_deficits else 1.0
                    for sid, baseline in baselines.items()) + (1.0,)
    rows, rates, resources, attempts, reference, adjusted, refresh, failure, settled = priority(
        build_options(settings, completed_ships=completed_ships, season=season), settings, factors,
        remaining=remaining if settings.use_deficits else None, season=season)
    left_days = (deadline - start).days
    estimates = []
    targets = [(s["id"], s["name"]) for s in roster]
    if data["gear"]:
        targets.append(("gear", data["gear"]["name"]))
    for (target, name), rate in zip(targets, rates):
        left = remaining[target]
        finish = start if left == 0 else start + timedelta(days=math.ceil(left / rate)) if rate > 1e-9 else None
        needed = left / left_days if left_days > 0 else None
        estimates.append(Estimate(name, left, rate, needed, finish))
    text = export_filter(rows, settings.cutoff, settings.fallback, other_seasons_only=bool(completed_ships), season=season)
    if settings.use_deficits and not any(remaining.values()) and settings.mind == 0:
        text = ""
    return Result(rows, text, tuple(estimates), reference, adjusted, refresh, failure, *resources, attempts,
                  sum(rate for ship, rate in zip(roster, rates) if ship["rarity"] == "pr"),
                  sum(rate for ship, rate in zip(roster, rates) if ship["rarity"] == "dr"), rates[-1], settled)


def export_csv(result, path):
    with Path(path).open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["順位", "科研項目", "ALAS 條件", "代碼", "時數", "物資", "魔方", "部件", "分數", "估計選取比"])
        for row in result.rows:
            o = row.option
            writer.writerow([row.rank, o.label, o.selector, ", ".join(o.codes), o.hours, o.coins, o.cubes,
                             o.parts, round(row.score, 4), round(row.chosen, 5)])
