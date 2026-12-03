"""Create or delete the one-off H100 used to test the Halo runbook.

Usage:
  verda_box.py up STATE_JSON PUBKEY_FILE [spot]   create the box, wait for running, write id/ip/key id to STATE_JSON
  verda_box.py down STATE_JSON             delete the box with its OS volume, and the SSH key
Reads VERDA_CLIENT_ID and VERDA_CLIENT_SECRET from the environment.
"""

import json
import os
import sys
import time

from verda import VerdaClient
from verda.constants import Actions, InstanceStatus

TYPES = ["1H100.80S.30V", "1H100.80S.32V"]
LOCATIONS = ["FIN-01", "FIN-02", "FIN-03"]
# The docs' `ubuntu-24.04-cuda-13.0-open-docker` returns "Operating system or volume not found"; `v.images.get()` lists these.
IMAGE = "24.04.cuda13.4.docker"


def client() -> VerdaClient:
    return VerdaClient(os.environ["VERDA_CLIENT_ID"], os.environ["VERDA_CLIENT_SECRET"])


def up(state_path: str, pubkey_path: str, market: str = "on-demand") -> None:
    v = client()
    spot = market == "spot"
    choice = next(
        (
            (t, loc)
            for t in TYPES
            for loc in LOCATIONS
            if v.instances.is_available(t, is_spot=spot, location_code=loc)
        ),
        None,
    )
    if choice is None:
        sys.exit(f"no {market} {TYPES} in {LOCATIONS}")
    instance_type, location = choice
    key = v.ssh_keys.create("ph-halo-test", open(pubkey_path).read().strip())
    state = {"ssh_key_id": key.id, "instance_type": instance_type, "location": location}
    # Written before create() so a crash mid-create still leaves the key id for `down`.
    json.dump(state, open(state_path, "w"))
    t0 = time.monotonic()
    inst = v.instances.create(
        instance_type=instance_type,
        image=IMAGE,
        hostname="ph-halo-test",
        description="postharmonic Halo runbook test; delete after use",
        ssh_key_ids=[key.id],
        location=location,
        # An evicted spot box would otherwise leave its OS volume detached and billable.
        os_volume={"name": "ph-halo-test-os", "size": 200, "on_spot_discontinue": "delete_permanently"},
        is_spot=spot,
    )
    state["instance_id"] = inst.id
    json.dump(state, open(state_path, "w"))
    while inst.status != InstanceStatus.RUNNING:
        if time.monotonic() - t0 > 900:
            sys.exit(f"instance {inst.id} not running after 15 min (status {inst.status}); run `down`")
        time.sleep(10)
        inst = v.instances.get_by_id(inst.id)
    state.update(ip=inst.ip, os_volume_id=inst.os_volume_id, seconds_to_running=round(time.monotonic() - t0))
    json.dump(state, open(state_path, "w"))
    print(json.dumps(state))


def down(state_path: str) -> None:
    v = client()
    state = json.load(open(state_path))
    if "instance_id" in state:
        inst = v.instances.get_by_id(state["instance_id"])
        volumes = [inst.os_volume_id] if inst.os_volume_id else None
        v.instances.action(inst.id, Actions.DELETE, volume_ids=volumes, delete_permanently=bool(volumes))
        print("deleted instance", inst.id, "and volume", volumes)
    v.ssh_keys.delete_by_id(state["ssh_key_id"])
    print("deleted ssh key", state["ssh_key_id"])


if __name__ == "__main__":
    {"up": up, "down": down}[sys.argv[1]](*sys.argv[2:])
