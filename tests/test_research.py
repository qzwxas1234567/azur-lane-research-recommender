
import csv
from datetime import date
from pathlib import Path
import re
import tempfile
import unittest

import research as r


class ResearchTests(unittest.TestCase):
    def setUp(self):
        self.ships = {k: r.ShipProgress(0, 0, 500) for k in r.SHIP_IDS}
        self.gear = r.GearProgress(0, 0, 5)

    def test_defaults(self):
        s = r.Settings()
        self.assertEqual((s.coins, s.cubes, s.mind, s.casual, s.cutoff), (0, 0, 0, 0, 14))
        self.assertEqual((s.dr_to_pr, s.gear_to_dr), (1e16, 100))

    def test_all_seasons_have_rosters_and_matching_research(self):
        self.assertEqual(tuple(r.SEASONS), tuple(range(1, 10)))
        self.assertEqual(sum(map(len, r.PROJECTS.values())), 674)
        for season, data in r.SEASONS.items():
            with self.subTest(season=season):
                profile = r.default_profile(season)
                ships = {sid: r.ShipProgress(**p) for sid, p in profile["ships"].items()}
                gear = r.GearProgress(**profile["gear"]) if profile["gear"] else None
                report = r.simulate(r.Settings(), ships, gear, date(2027, 7, 7), season=season)
                self.assertEqual(len(ships), 6 if season < 3 else 5)
                self.assertEqual(len(report.estimates), len(ships) + bool(data["gear"]))
                self.assertEqual({row.option.recipient for row in report.rows if row.option.recipient}, set(ships))
                self.assertTrue(all(row.option.selector.startswith(f"S{season}-") for row in report.rows))
                self.assertTrue(all(row.option.reward[-2] == 0 for row in report.rows) if season == 1 else gear is not None)
        self.assertEqual(r.ship_goals("pr", 1)[r.FATE], 428)
        self.assertEqual(r.ship_goals("pr", 2)[r.FATE], 403)

    def test_legacy_regression(self):
        # Rounded values are from the original workbook using E9=1e17,
        # E10=100, E7=200, and an E11 threshold of 16.
        settings = r.Settings(mind=200, dr_to_pr=1e17, gear_to_dr=100, cutoff=16)
        report = r.priority(r.legacy_options(), settings, (1.0,) * len(r.TARGETS), historical=True)
        _, rates, _, _, reference, adjusted, refresh, fail, settled = report
        self.assertTrue(settled)
        self.assertAlmostEqual(reference, 1781.5635206110283, places=6)
        self.assertAlmostEqual(adjusted, 1798.2454336403493, places=4)
        self.assertAlmostEqual(refresh, .06727358197254318)
        self.assertAlmostEqual(fail, .00018851765902903571)
        self.assertAlmostEqual(rates[r.TARGETS.index("gear")], .8527869299659259)

    def test_progress_accounts_for_level_and_crafted_gear(self):
        self.ships["valparaiso"] = r.ShipProgress(27, 9, 513)
        self.assertEqual(r.deficits(self.ships, r.GearProgress(1, 53, 4))["valparaiso"], 111)
        self.assertEqual(r.deficits(self.ships, r.GearProgress(1, 53, 4))["gear"], 97)
        self.assertEqual(r.deficits(self.ships, r.GearProgress(7, 0, 4))["gear"], 0)

    def test_ship_goal_presets_match_planned_blueprints(self):
        self.assertEqual(r.SHIP_GOALS["dr"], {r.LEVEL_30: 513, r.FATE: 548})
        self.assertEqual(r.SHIP_GOALS["pr"], {r.LEVEL_30: 343, r.FATE: 378})
        self.assertEqual(r.ship_goal_selection("pr", 343), r.LEVEL_30)
        self.assertEqual(r.ship_goal_selection("dr", 548), r.FATE)
        self.assertEqual(r.ship_deficit("dr", r.ShipProgress(27, 9, r.SHIP_GOALS["dr"][r.FATE])), 146)

    def test_legal_selectors_match_intended_candidates(self):
        # The subset of ALAS selector.py's grammar this application emits.
        pattern = re.compile(
            r"(s[1-9])?-?(" + "|".join(r.SHIP_IDS) +
            r")?(dr|pry)?([bcdeghqt])?-?(\d{3})?(\d\.\d|\d\d?)?", re.I)
        options = [o for o in r.build_options(r.Settings()) if o.offered]
        self.assertEqual(len(options), 36)
        for o in options:
            with self.subTest(o.selector):
                m = pattern.fullmatch(o.selector)
                self.assertIsNotNone(m)
                series, ship, rarity, kind, number, duration = m.groups()
                actual = set()
                for p in r.PROJECT_DATA["projects"]:
                    p_kind, p_number, _ = p["name"].split("-")
                    p_ship = r.project_rule(p)[2]
                    if (series == f"S{p['series']}" and (not ship or ship == p_ship)
                        and (not kind or kind == p_kind) and (not number or number == p_number)
                        and (not duration or float(duration)*3600 == p["time"])):
                        actual.add(p["name"])
                self.assertEqual(actual, set(o.codes))

    def test_available_resources_and_reset_position(self):
        s = r.Settings(cutoff=3, allow_coins=False, allow_cubes=False, allow_parts=False,
                       allow_scrap=False, fallback="cheapest")
        result = r.simulate(s, self.ships, self.gear, date(2027,7,7), today=date(2026,12,9))
        parts = result.filter_string.split(" > ")
        self.assertEqual(parts[3], "reset")
        self.assertEqual(parts[-1], "cheapest")
        self.assertTrue(all((row.option.coins, row.option.cubes, row.option.parts) == (0,0,0)
                            for row in result.rows))
        self.assertFalse(any("-E-" in item for item in parts))

    def test_user_deficits_change_rank(self):
        deadline, now = date(2027,7,7), date(2026,12,9)
        s = r.Settings()
        self.ships["maximmelmann"] = r.ShipProgress(0, 471, 500)
        one = r.simulate(s, self.ships, self.gear, deadline, now)
        self.ships["maximmelmann"] = r.ShipProgress(0, 0, 500)
        self.ships["valparaiso"] = r.ShipProgress(0, 471, 500)
        two = r.simulate(s, self.ships, self.gear, deadline, now)
        a, b = "S9-maximmelmann-0.5", "S9-valparaiso-0.5"
        self.assertGreater(one.filter_string.index(a), one.filter_string.index(b))
        self.assertLess(two.filter_string.index(a), two.filter_string.index(b))

    def test_targeted_projects_share_a_rank_and_reset_never_splits_them(self):
        deadline = date(2027, 7, 7)
        result = r.simulate(r.Settings(), self.ships, self.gear, deadline)
        self.assertEqual({row.rank for row in result.rows}, set(range(1, result.rows[-1].rank + 1)))
        for hours in (0.5, 2.5, 5, 8):
            for ships in (r.DR_IDS, r.PR_IDS):
                selectors = {f"S9-{sid}-{hours:g}" for sid in ships}
                ranks = {row.rank for row in result.rows if row.option.selector in selectors}
                self.assertEqual(len(ranks), 1, selectors)
                cutoff = ranks.pop()
                report = r.simulate(r.Settings(cutoff=cutoff), self.ships, self.gear, deadline)
                before, _, after = report.filter_string.partition(" > reset")
                self.assertTrue(selectors.issubset(before.split(" > ")), selectors)
                self.assertTrue(selectors.isdisjoint(after.split(" > ")), selectors)
                self.assertEqual(set(before.split(" > ")),
                                 {row.option.selector for row in report.rows if row.rank <= cutoff})

    def test_equal_blueprint_gaps_are_weighted_equally_across_presets(self):
        self.ships["maximmelmann"] = r.ShipProgress(0, 13, 513)
        self.ships["valparaiso"] = r.ShipProgress(0, 48, 548)
        result = r.simulate(r.Settings(), self.ships, self.gear, date(2027, 7, 7))
        rows = {row.option.selector: row for row in result.rows}
        a, b = rows["S9-maximmelmann-0.5"], rows["S9-valparaiso-0.5"]
        self.assertEqual(a.rank, b.rank)
        self.assertAlmostEqual(a.score, b.score)

    def test_completed_ships_only_keep_half_hour_projects(self):
        self.ships["maximmelmann"] = r.ShipProgress(30, 35, 548)
        self.ships["orage"] = r.ShipProgress(30, 60, 378)
        self.ships["valparaiso"] = r.ShipProgress(30, 34, 548)
        for use_deficits in (True, False):
            settings = r.Settings(use_deficits=use_deficits)
            result = r.simulate(settings, self.ships, self.gear, date(2027, 7, 7))
            selectors = set(result.filter_string.split(" > "))
            for sid in ("maximmelmann", "orage"):
                self.assertEqual({row.option.hours for row in result.rows if row.option.recipient == sid}, {0.5})
                self.assertEqual({rule for rule in selectors if rule.startswith(f"S9-{sid}-")},
                                 {f"S9-{sid}-0.5"})
            self.assertTrue({f"S9-valparaiso-{hours:g}" for hours in (0.5, 2.5, 5, 8)} <= selectors)
            self.assertIn("S9-Q0.5", selectors)
            self.assertEqual({row.rank for row in result.rows}, set(range(1, result.rows[-1].rank + 1)))

    def test_fallback_cannot_restore_completed_ship_projects(self):
        self.ships["maximmelmann"] = r.ShipProgress(30, 35, 548)
        for fallback, first, last in (("shortest", "0.5", "12"), ("cheapest", "Q1", "H4")):
            with self.subTest(fallback=fallback):
                report = r.simulate(r.Settings(fallback=fallback), self.ships, self.gear, date(2027, 7, 7))
                tail = report.filter_string.split(" > ")[len(report.rows) + 1:]
                self.assertEqual(tail[:8], [f"S{series}-{first}" for series in range(1, 9)])
                self.assertEqual(tail[-8:], [f"S{series}-{last}" for series in range(1, 9)])
                self.assertTrue(all(re.fullmatch(r"S[1-8]-[A-Z]?\d+(?:\.\d)?", item) for item in tail))

    def test_blank_filter_for_no_eligible_option(self):
        result = r.simulate(r.Settings(max_hours=0.25), self.ships, self.gear, date(2027,7,7))
        self.assertEqual(result.rows, ())
        self.assertEqual(result.filter_string, "")
        self.assertEqual(result.daily_research, 0)
        self.assertTrue(all(e.finish is None for e in result.estimates))

    def test_past_deadline_and_csv(self):
        result = r.simulate(r.Settings(), self.ships, self.gear, date(2026,7,7), date(2026,12,9))
        self.assertTrue(all(e.needed_daily is None for e in result.estimates))
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp)/"test.csv"
            r.export_csv(result, file)
            with file.open(encoding="utf-8-sig", newline="") as stream:
                lines = list(csv.reader(stream))
        self.assertEqual(len(lines), len(result.rows)+1)
        self.assertEqual(lines[1][2], result.rows[0].option.selector)
        self.assertEqual([int(line[0]) for line in lines[1:]], [row.rank for row in result.rows])


if __name__ == "__main__":
    unittest.main()
