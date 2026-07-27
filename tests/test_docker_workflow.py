from pathlib import Path

import yaml


def test_docker_workflow_builds_multi_arch_ghcr_image_on_tags():
    workflow_path = Path(".github/workflows/docker.yml")
    assert workflow_path.exists()

    workflow = yaml.safe_load(workflow_path.read_text(encoding="utf-8"))

    assert workflow["name"] == "Build and Push Multi-Arch Docker Image"
    assert workflow["env"]["IMAGE_NAME"] == "douyin-downloader"
    assert workflow["on"]["push"]["tags"] == ["v*"]
    assert workflow["permissions"]["contents"] == "read"
    assert workflow["permissions"]["packages"] == "write"

    build_job = workflow["jobs"]["build"]
    included = build_job["strategy"]["matrix"]["include"]
    assert {"platform": "linux/amd64", "arch": "amd64", "runner": "ubuntu-latest"} in included
    assert {
        "platform": "linux/arm64",
        "arch": "arm64",
        "runner": "ubuntu-24.04-arm",
    } in included

    build_steps = build_job["steps"]
    assert any(step.get("uses") == "docker/login-action@v3" for step in build_steps)
    assert any(step.get("uses") == "docker/build-push-action@v6" for step in build_steps)

    merge_steps = workflow["jobs"]["merge"]["steps"]
    merge_script = "\n".join(str(step.get("run", "")) for step in merge_steps)
    assert "docker buildx imagetools create" in merge_script
    assert ":latest" in merge_script
