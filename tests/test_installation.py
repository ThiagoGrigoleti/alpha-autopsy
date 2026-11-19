from importlib.metadata import distribution

import alpha_autopsy


def test_project_installs_with_its_importable_package() -> None:
    assert distribution("alpha-autopsy").metadata["Name"] == "alpha-autopsy"
    assert alpha_autopsy.__package__ == "alpha_autopsy"
