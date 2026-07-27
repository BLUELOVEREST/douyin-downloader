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


def test_gitea_workflow_builds_amd64_registry_image_on_tags():
    workflow_path = Path(".gitea/workflows/release-image.yml")
    assert workflow_path.exists()

    workflow = yaml.safe_load(workflow_path.read_text(encoding="utf-8"))

    assert workflow["name"] == "Build And Push Release Image"
    assert workflow["on"]["push"]["tags"] == ["v*"]

    job = workflow["jobs"]["build-and-push"]
    assert job["runs-on"] == "ci"
    assert job["env"]["REGISTRY"] == "192.168.200.101:54453"
    assert job["env"]["IMAGE_REPOSITORY"] == "zhangzhicheng/eric-douyin-downloader"
    assert job["env"]["APT_MIRROR"] == "http://mirrors.tuna.tsinghua.edu.cn/debian"
    assert job["env"]["PIP_INDEX_URL"] == "https://pypi.tuna.tsinghua.edu.cn/simple"

    scripts = "\n".join(str(step.get("run", "")) for step in job["steps"])
    assert "--platform linux/amd64" in scripts
    assert "--build-arg VERSION=${GITHUB_REF_NAME}" in scripts
    assert "--build-arg APT_MIRROR=${APT_MIRROR}" in scripts
    assert "--build-arg PIP_INDEX_URL=${PIP_INDEX_URL}" in scripts
    assert "${REGISTRY}/${IMAGE_REPOSITORY}:${GITHUB_REF_NAME}" in scripts
    assert "${REGISTRY}/${IMAGE_REPOSITORY}:latest" in scripts
    assert "${REGISTRY}/${IMAGE_REPOSITORY}:sha-${GITHUB_SHA}" in scripts
