"""Run with: python3 -m unittest discover city"""
import datetime as dt
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import build_city

ROOT = Path(__file__).parent.parent
THIS_YEAR = dt.datetime.now(dt.timezone.utc).year
LAST_YEAR = THIS_YEAR - 1


def fake_api(query, **_):
    """Three contributions on 1 January this year, seven on 31 December last year."""
    def calendar(*days):
        return {"contributionCalendar": {"weeks": [{"contributionDays": [
            {"date": date, "contributionCount": n, "contributionLevel": "FIRST_QUARTILE"} for date, n in days]}]}}
    new, old = (f"{THIS_YEAR}-01-01", 3), (f"{LAST_YEAR}-12-31", 7)
    if "contributionYears" in query:
        return {"user": {"contributionsCollection": {"contributionYears": [THIS_YEAR, LAST_YEAR], **calendar(old, new)}}}
    if "repositories(" in query:
        return {"user": {"repositories": {"totalCount": 0, "nodes": [], "pageInfo": {"hasNextPage": False}}}}
    return {"user": {f"y{THIS_YEAR}": calendar(new), f"y{LAST_YEAR}": calendar(old)}}


class YearTest(unittest.TestCase):
    def test_each_city_shows_only_its_own_year(self):
        env = {"USERNAME": "someone", "YEARS": str(LAST_YEAR), "STATS_TOKEN": "", "LANDMARKS": ""}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, env), \
                mock.patch.object(build_city, "OUT", Path(tmp)), mock.patch.object(build_city, "api", fake_api):
            build_city.main()
            current = (Path(tmp) / "city.svg").read_text()
            past = (Path(tmp) / f"city-{LAST_YEAR}.svg").read_text()
        self.assertIn("city of 3 contributions", current)
        self.assertIn(f">in {THIS_YEAR}<", current)
        self.assertIn("city of 7 contributions", past)
        self.assertIn(f">in {LAST_YEAR}<", past)

    def test_readme_has_a_button_for_every_past_year(self):
        workflow = (ROOT / ".github/workflows/profile-3d.yml").read_text()
        years = re.search(r"YEARS: (.+)", workflow)[1].split(",")
        self.assertEqual(re.findall(r"city/year-(\d+)\.md", (ROOT / "README.md").read_text()), years)
        self.assertIn("2026", years)


if __name__ == "__main__":
    unittest.main()
