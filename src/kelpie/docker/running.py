# SPDX-License-Identifier: AGPL-3.0-or-later
"""The images a stack's services run, as Docker reports them."""

from dataclasses import dataclass

from kelpie.docker.client import ClusterReader, NotFound
from kelpie.docker.views import STACK_LABEL
from kelpie.models import Stack, StackType
from kelpie.registries.reference import InvalidReference, parse_reference

COMPOSE_PROJECT = "com.docker.compose.project"
COMPOSE_SERVICE = "com.docker.compose.service"


async def stack_running(reader: ClusterReader, stack: Stack) -> bool:
    """Whether any service or container of the stack still exists."""
    if stack.type == StackType.SWARM:
        return bool(await reader.services(label=f"{STACK_LABEL}={stack.name}"))
    return bool(await reader.containers(f"{COMPOSE_PROJECT}={stack.name}"))


@dataclass(frozen=True)
class RunningImage:
    # As written in the compose file, without the digest Swarm pins it to.
    image: str
    digest: str | None

    @property
    def pinned(self) -> str:
        """The image by digest when the digest is known, otherwise by name."""
        return f"{self.image}@{self.digest}" if self.digest else self.image


async def running_images(reader: ClusterReader, stack: Stack) -> dict[str, RunningImage]:
    """Images by service name. Raises DockerUnavailable or NotSwarmManager like the reader."""
    if stack.type == StackType.COMPOSE:
        return await _containers(reader, stack)
    result = {}
    prefix = f"{stack.name}_"
    for service in await reader.services(label=f"{STACK_LABEL}={stack.name}"):
        spec = service.get("Spec", {})
        name = str(spec.get("Name", ""))
        image = str(spec.get("TaskTemplate", {}).get("ContainerSpec", {}).get("Image", ""))
        if not name.startswith(prefix) or not image:
            continue
        base, _, digest = image.partition("@")
        result[name.removeprefix(prefix)] = RunningImage(base, digest or None)
    return result


async def _containers(reader: ClusterReader, stack: Stack) -> dict[str, RunningImage]:
    result: dict[str, RunningImage] = {}
    for container in await reader.containers(f"{COMPOSE_PROJECT}={stack.name}"):
        service = str(container.get("Labels", {}).get(COMPOSE_SERVICE, ""))
        image = str(container.get("Image", ""))
        if not service or not image or service in result or container.get("State") != "running":
            continue
        base, _, digest = image.partition("@")
        result[service] = RunningImage(
            base, digest or await _repo_digest(reader, str(container.get("ImageID", "")), base)
        )
    return result


async def _repo_digest(reader: ClusterReader, image_id: str, name: str) -> str | None:
    """The registry digest of a local image, from the RepoDigests entry for its repository."""
    try:
        ref = parse_reference(name)
        inspected = await reader.image(image_id)
    except (InvalidReference, NotFound):
        return None
    for repo_digest in inspected.get("RepoDigests") or []:
        try:
            found = parse_reference(repo_digest)
        except InvalidReference:
            continue
        if found.digest and (found.registry, found.repository) == (ref.registry, ref.repository):
            return found.digest
    return None
