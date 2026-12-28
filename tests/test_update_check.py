"""The check for a newer version of the app."""


def test_version_parsing_and_compare():
    from utils import updates as U
    assert U.parse_version("v2.4.0") == (2, 4) == U.parse_version("2.4")
    assert U.parse_version("1.0.1.2") == (1, 0, 1, 2) and U.parse_version("nightly") is None
    assert U.is_newer("v2.4.1", "2.4.0") and U.is_newer("v2.10.0", "2.9.9")
    assert not U.is_newer("v2.0.1", "2.4.0") and not U.is_newer("v2.4.0", "2.4.0")
    assert not U.is_newer("junk", "2.4.0")


def test_release_from_github_json_and_offer_rules():
    import datetime as dt
    from utils import updates as U
    rel = U.release_from_json({"tag_name": "v2.5.0", "name": "2.5.0", "html_url": "https://github.com/x/r",
                               "body": "## New\n* thing", "assets": [
                                   {"name": "LibraryOfYore_Setup.exe", "browser_download_url": "https://dl/x.exe"},
                                   {"name": "extension.zip", "browser_download_url": "https://dl/e.zip"}]})
    assert rel.installer_url == "https://dl/x.exe" and rel.page_url == "https://github.com/x/r"
    assert U.short_notes(rel.notes) == "New\n thing"
    assert U.worth_offering(rel, "2.4.0", {})
    assert not U.worth_offering(rel, "2.4.0", {"skipped_version": "2.5.0"})
    assert U.worth_offering(rel, "2.4.0", {"skipped_version": "2.5.0"}, manual=True)
    assert not U.worth_offering(rel, "2.5.0", {})
    now = dt.datetime(2026, 12, 21, 12)
    assert U.check_due({}, now) and not U.check_due({"check_for_updates": False}, now)
    assert not U.check_due({"last_update_check": "2026-12-21T01:00:00"}, now)
    assert U.check_due({"last_update_check": "2026-12-20T11:00:00"}, now)
