"""Back up / restore docker named volumes through the Docker API.

No static mounts: a throwaway container (created, never started) gets the volume mounted, and the
volume content is streamed in/out with get_archive/put_archive. The tar keeps owners and modes.
"""

import contextlib
import tempfile

HELPER_IMAGE = "alpine:3"
MOUNT = "/data"


def _client():
    import docker  # noqa — optional dep, only needed when volumes are used

    return docker.from_env(timeout=120)


def _volume_name(client, key: str) -> str:
    """Compose prefixes volume names with the project; the label holds the plain key."""
    found = client.volumes.list(filters={"label": f"com.docker.compose.volume={key}"})
    if not found:
        raise RuntimeError(f"Docker volume for compose key {key!r} not found")
    return found[0].name


@contextlib.contextmanager
def _helper(client, volume: str, read_only: bool):
    import docker

    try:
        client.images.get(HELPER_IMAGE)
    except docker.errors.ImageNotFound:
        client.images.pull(HELPER_IMAGE)
    container = client.containers.create(
        HELPER_IMAGE, command="true",
        volumes={volume: {"bind": MOUNT, "mode": "ro" if read_only else "rw"}},
    )
    try:
        yield container
    finally:
        container.remove(force=True)


def backup_volume(key: str, tar_path: str) -> None:
    client = _client()
    with _helper(client, _volume_name(client, key), read_only=True) as c:
        stream, _ = c.get_archive(MOUNT + "/.")
        with open(tar_path, "wb") as f:
            for chunk in stream:
                f.write(chunk)


def restore_volume(key: str, tar_path: str) -> None:
    """Merge the tar into the volume (existing files are overwritten, others kept)."""
    client = _client()
    with _helper(client, _volume_name(client, key), read_only=False) as c:
        with open(tar_path, "rb") as f:
            if not c.put_archive(MOUNT, f):
                raise RuntimeError(f"Restoring volume {key!r} failed")


def tar_directory(src_dir: str) -> str:
    """Legacy backups stored volumes as plain directories; tar one so it can be restored."""
    import tarfile

    tmp = tempfile.NamedTemporaryFile(suffix=".tar", delete=False)
    tmp.close()
    with tarfile.open(tmp.name, "w") as tar:
        tar.add(src_dir, arcname=".")
    return tmp.name
