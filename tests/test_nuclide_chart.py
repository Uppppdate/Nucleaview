from types import SimpleNamespace

from gui.nuclide_chart import DECAY_COLORS, decay_category


def make_nuclide(*, stable=False, half_life="", branches=None, decays=None):
    return SimpleNamespace(
        stable=stable,
        half_life=half_life,
        branches=branches or [],
        decays=decays or [],
    )


def test_decay_category_uses_stable_marker_first():
    assert decay_category(make_nuclide(stable=True, decays=[("A", "daughter")])) == "Stable"
    assert DECAY_COLORS["Stable"].isValid()


def test_decay_category_maps_main_decay_modes():
    assert decay_category(make_nuclide(branches=[{"mode": "A"}])) == "Alpha"
    assert decay_category(make_nuclide(branches=[{"mode": "B-"}])) == "Beta-"
    assert decay_category(make_nuclide(branches=[{"mode": "EC"}])) == "Beta+/EC"
    assert decay_category(make_nuclide(branches=[{"mode": "SF"}])) == "Fission"


def test_decay_category_uses_legacy_decay_list_when_branches_missing():
    assert decay_category(make_nuclide(decays=[("B+", "daughter")])) == "Beta+/EC"
    assert decay_category(make_nuclide(decays=[("P", "daughter")])) == "Other"


def test_decay_category_does_not_guess_missing_decay_data():
    assert decay_category(make_nuclide()) == "Unknown"
