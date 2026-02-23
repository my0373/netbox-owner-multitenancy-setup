#!/usr/bin/env python3
"""
Clean up all objects created by provision.py.

Reads state.json and deletes objects in reverse dependency order
to avoid foreign key constraint violations.
"""

import json
import os
import sys
from pathlib import Path

import requests

NETBOX_URL = os.environ.get("NETBOX_URL", "https://your-instance.cloud.netboxapp.com")
ADMIN_TOKEN = os.environ.get("NETBOX_TOKEN", "nbt_XXXX.XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX")

# Deletion order: most-dependent first, least-dependent last.
# Each entry: (state key in all_created_ids, API endpoint)
DELETION_ORDER = [
    ("tokens", "users/tokens"),
    ("devices", "dcim/devices"),
    ("racks", "dcim/racks"),
    ("vlans", "ipam/vlans"),
    ("prefixes", "ipam/prefixes"),
    ("sites", "dcim/sites"),
    ("device_types", "dcim/device-types"),
    ("device_roles", "dcim/device-roles"),
    ("manufacturers", "dcim/manufacturers"),
    ("owners", "users/owners"),
    ("owner_groups", "users/owner-groups"),
]

# Permissions and users are deleted separately since they use different state keys
PERMISSION_NAMES = [
    "MT - View Own Objects",
    "MT - Modify Own Objects",
    "MT - Create Own Objects",
    "MT - View Shared Infrastructure",
    "MT - Admin Full Access",
]

USER_NAMES = ["mt-admin", "mt-maths-user", "mt-science-user"]
GROUP_NAMES = ["somerset-maths", "somerset-science"]


def delete_object(session: requests.Session, endpoint: str, obj_id: int, name: str) -> bool:
    url = f"{NETBOX_URL}/api/{endpoint.strip('/')}/{obj_id}/"
    resp = session.delete(url)
    if resp.status_code == 204:
        print(f"  Deleted: {name} (id={obj_id})")
        return True
    elif resp.status_code == 404:
        print(f"  Already gone: {name} (id={obj_id})")
        return True
    else:
        print(f"  FAILED to delete {name} (id={obj_id}): {resp.status_code}")
        try:
            print(f"    {resp.json()}")
        except Exception:
            print(f"    {resp.text}")
        return False


def find_by_name(session: requests.Session, endpoint: str, name_field: str, name: str) -> int | None:
    url = f"{NETBOX_URL}/api/{endpoint.strip('/')}/"
    resp = session.get(url, params={name_field: name})
    if resp.status_code != 200:
        return None
    for r in resp.json().get("results", []):
        if r.get(name_field) == name:
            return r["id"]
    return None


def main():
    session = requests.Session()
    session.headers.update({
        "Authorization": f"Bearer {ADMIN_TOKEN}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    })

    state_path = Path(__file__).parent / "state.json"
    state = {}
    if state_path.exists():
        with open(state_path) as f:
            state = json.load(f)
    all_ids = state.get("all_created_ids", {})

    print(f"Cleaning up NetBox at {NETBOX_URL}")
    print("=" * 60)

    # Delete objects from state.json in dependency order
    for state_key, endpoint in DELETION_ORDER:
        items = all_ids.get(state_key, {})
        if not items:
            continue
        print(f"\n-- Deleting {state_key} --")
        for name, obj_id in items.items():
            delete_object(session, endpoint, obj_id, name)

    # Delete permissions by name lookup
    print("\n-- Deleting permissions --")
    for perm_name in PERMISSION_NAMES:
        perm_id = find_by_name(session, "users/permissions", "name", perm_name)
        if perm_id:
            delete_object(session, "users/permissions", perm_id, perm_name)
        else:
            print(f"  Not found: {perm_name}")

    # Delete users
    print("\n-- Deleting users --")
    for username in USER_NAMES:
        uid = find_by_name(session, "users/users", "username", username)
        if uid:
            delete_object(session, "users/users", uid, username)
        else:
            print(f"  Not found: {username}")

    # Delete groups
    print("\n-- Deleting groups --")
    for group_name in GROUP_NAMES:
        gid = find_by_name(session, "users/groups", "name", group_name)
        if gid:
            delete_object(session, "users/groups", gid, group_name)
        else:
            print(f"  Not found: {group_name}")

    print("\n" + "=" * 60)
    print("CLEANUP COMPLETE")
    print("=" * 60)

    if state_path.exists():
        state_path.unlink()
        print("Removed state.json")


if __name__ == "__main__":
    main()
