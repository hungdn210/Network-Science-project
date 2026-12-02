import os
import shutil
import subprocess
import sys

from wtad.config import PROJECT_ROOT
from wtad.figure_output import save_figure


def test_s1_synthetic_cli_rebuilds_identical_bytes(tmp_path):
    outputs = []
    entry_point = (
        "from pathlib import Path\n"
        "from wtad import config\n"
        "config.PROJECT_ROOT = Path.cwd()\n"
        "from wtad.cli import main\n"
        "raise SystemExit(main(['supporting', '--s1', '--synthetic']))\n"
    )
    for seed in (17, 73):
        project = tmp_path / f"project-{seed}"
        (project / "config").mkdir(parents=True)
        shutil.copyfile(PROJECT_ROOT / "config/project.toml", project / "config/project.toml")
        subprocess.run([sys.executable, "-c", entry_point], cwd=project, check=True,
                       env=os.environ | {"PYTHONHASHSEED": str(seed)})
        outputs.append((project / "results/s1_synthetic.json").read_bytes())
    assert outputs[0] == outputs[1]


def test_figure_export_ignores_build_timestamp_and_path(tmp_path, monkeypatch):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    figure = Figure(figsize=(2, 2))
    FigureCanvasAgg(figure)
    axis = figure.subplots()
    axis.plot([0, 1], [0, 1], marker="o")
    for suffix in (".png", ".pdf", ".svg"):
        first = tmp_path / f"first{suffix}"
        second = tmp_path / f"second{suffix}"
        monkeypatch.setenv("SOURCE_DATE_EPOCH", "946684800")
        save_figure(figure, first)
        monkeypatch.setenv("SOURCE_DATE_EPOCH", "978307200")
        save_figure(figure, second)
        assert first.read_bytes() == second.read_bytes()
