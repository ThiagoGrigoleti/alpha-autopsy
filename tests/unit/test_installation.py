from importlib.metadata import distribution

import rift
from rift.cli import main


def test_project_installs_with_its_importable_package() -> None:
    project = distribution("rift-bench")
    assert project.metadata["Name"] == "rift-bench"
    assert rift.__package__ == "rift"
    (entry_point,) = project.entry_points.select(group="console_scripts", name="rift")
    assert entry_point.load() is main
