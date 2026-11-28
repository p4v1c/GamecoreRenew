"""LaunchBox lookups translate a system id through parser.PLATFORMS.

switch2 was missing, so the search asked LaunchBox for the platform "switch2",
which does not exist: Ocarina of Time (Switch 2) got no cover and Mario Kart
World kept ScreenScraper's blank back plate instead of LaunchBox's real back.
"""
from backend.services.gamemedia.parser import PLATFORMS


def test_switch2_maps_to_its_launchbox_platform():
    assert PLATFORMS["switch2"] == "Nintendo Switch 2"
    assert PLATFORMS["switch"] == "Nintendo Switch"
