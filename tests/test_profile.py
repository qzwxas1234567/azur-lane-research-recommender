from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import app
import research


class ProfileTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        folder = Path(temporary.name)
        for attribute, value in (("PROFILE", folder / "profile.json"), ("APPEARANCE", folder / "appearance.json")):
            change = patch.object(app, attribute, value)
            change.start()
            self.addCleanup(change.stop)

    def test_new_profile_uses_today_and_new_progress_defaults(self):
        profile = app.load_profile()
        self.assertEqual(profile["deadline"], date.today().isoformat())
        for season in research.SEASONS:
            with self.subTest(season=season):
                progress = app.season_progress(profile, season)
                self.assertTrue(all((ship["level"], ship["blueprints"]) == (1, 0)
                                    for ship in progress["ships"].values()))
                self.assertEqual(progress["gear"], {"owned": 0, "blueprints": 0, "goal": 1} if season > 1 else None)
        self.assertFalse(app.PROFILE.exists())

    def test_legacy_date_is_shared_but_each_season_keeps_its_goals(self):
        second = research.default_profile(2)
        second["ships"]["seattle"]["goal"] = 343
        second["gear"]["goal"] = 2
        second["deadline"] = "2027-07-06"
        ninth = research.default_profile(9)
        ninth["ships"]["valparaiso"]["level"] = 27
        ninth["gear"]["goal"] = 5
        ninth["deadline"] = "2027-07-07"
        app.write_profile({"seasons": {"2": second, "9": ninth}})
        profile = app.load_profile()
        self.assertEqual(profile["deadline"], "2027-07-07")
        self.assertEqual(app.season_progress(profile, 2)["deadline"], "2027-07-07")
        self.assertEqual(app.season_progress(profile, 2)["ships"]["seattle"]["goal"], 343)
        self.assertEqual(app.season_progress(profile, 2)["gear"]["goal"], 2)
        self.assertEqual(app.season_progress(profile, 9)["gear"]["goal"], 5)
        self.assertEqual(app.season_progress(profile, 9)["ships"]["valparaiso"]["level"], 27)
        self.assertTrue(all("deadline" not in data for data in profile["seasons"].values()))

    def test_older_flat_profile_keeps_the_deadline_and_ship_progress(self):
        ninth = research.default_profile(9)
        ninth["deadline"] = "2027-07-07"
        ninth["ships"]["duncan"]["blueprints"] = 50
        app.write_profile(ninth)
        profile = app.load_profile()
        self.assertEqual(profile["deadline"], "2027-07-07")
        self.assertEqual(app.season_progress(profile, 9)["ships"]["duncan"]["blueprints"], 50)

    def test_appearance_preference_is_independent_of_research_progress(self):
        self.assertEqual(app.load_appearance(), "system")
        app.PROFILE.write_text("{", encoding="utf-8")
        app.write_local_json(app.APPEARANCE, "dark")
        self.assertEqual(app.load_appearance(), "dark")
        app.write_local_json(app.APPEARANCE, "system")
        self.assertEqual(app.load_appearance(), "system")
        app.write_local_json(app.APPEARANCE, ["unrecognized"])
        self.assertEqual(app.load_appearance(), "system")
        self.assertEqual(app.PROFILE.read_text(encoding="utf-8"), "{")
