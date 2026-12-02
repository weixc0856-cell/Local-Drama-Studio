import pytest

from drama_studio import paths
from drama_studio.application.operations import cli_task


def test_tasks_use_repo_relative_output_independent_of_cwd(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    src = checkout / "src"
    src.mkdir(parents=True)
    monkeypatch.setattr(paths, "repo_root", lambda: checkout)
    monkeypatch.setenv("DRAMA_OUTPUT_ROOT", "../external")
    monkeypatch.chdir(src)

    actual = cli_task.get_tasks_dir()

    assert actual == tmp_path / "external" / "tasks"
    assert list(checkout.iterdir()) == [src]


def test_unwritable_tasks_dir_does_not_launch_or_fall_back(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    external = tmp_path / "external"
    external.mkdir()
    (external / "tasks").touch()
    monkeypatch.setattr(paths, "repo_root", lambda: checkout)
    monkeypatch.setattr(cli_task, "REPO_ROOT", checkout)
    monkeypatch.setenv("DRAMA_OUTPUT_ROOT", str(external))

    def unexpected_launch(*args, **kwargs):
        pytest.fail("Unwritable task storage allowed a worker launch")

    monkeypatch.setattr(cli_task.subprocess, "Popen", unexpected_launch)

    with pytest.raises(OSError, match="Task storage is not writable"):
        cli_task.submit_async_cli(["image"], "image", "sample")

    assert list(checkout.iterdir()) == []


def test_output_root_inside_checkout_is_rejected(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "repo_root", lambda: tmp_path)
    monkeypatch.setenv("DRAMA_OUTPUT_ROOT", "studio_data")

    with pytest.raises(ValueError, match="outside the checkout"):
        paths.output_dir("tasks")

    assert not (tmp_path / "studio_data").exists()


def test_comfy_directories_match_launcher_args(tmp_path, monkeypatch):
    checkout = tmp_path / "checkout"
    checkout.mkdir()
    external = tmp_path / "content with spaces"
    monkeypatch.setattr(paths, "repo_root", lambda: checkout)
    monkeypatch.setenv("DRAMA_OUTPUT_ROOT", str(external))

    directories = paths.comfy_directories()
    args = paths.comfy_directory_args()
    options = dict(zip(args[::2], args[1::2], strict=True))

    for name in ("input", "output", "user", "previews"):
        assert directories[name] == external / "comfyui" / name
        assert options[f"--{name}-directory"] == str(directories[name])
    assert directories["temp"] == external / "comfyui" / "temp"
    assert options["--temp-directory"] == str(directories["temp"].parent)
    assert not external.exists()
