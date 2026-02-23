#!/usr/bin/env python3
"""
Provision NetBox 4.5.2 with multi-tenancy test infrastructure.

Creates users, groups, owners, infrastructure objects, permissions,
and API tokens to demonstrate owner-based multi-tenancy between
Somerset University's Maths and Science departments.
"""

import json
import os
import secrets
import string
import sys

import requests

NETBOX_URL = os.environ.get("NETBOX_URL", "https://your-instance.cloud.netboxapp.com")
ADMIN_TOKEN = os.environ.get("NETBOX_TOKEN", "nbt_XXXX.XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX")

USERS = {
    "mt-admin": {
        "username": "mt-admin",
        "password": "MTAdmin2026!",
        "first_name": "Admin",
        "last_name": "Multi-Tenancy",
        "email": "mt-admin@somerset.ac.uk",
        "is_active": True,
    },
    "mt-maths-user": {
        "username": "mt-maths-user",
        "password": "MTMaths2026!",
        "first_name": "Maths",
        "last_name": "User",
        "email": "maths@somerset.ac.uk",
        "is_active": True,
    },
    "mt-science-user": {
        "username": "mt-science-user",
        "password": "MTScience2026!",
        "first_name": "Science",
        "last_name": "User",
        "email": "science@somerset.ac.uk",
        "is_active": True,
    },
}

OBJECT_TYPES_OWNED = [
    "dcim.site",
    "dcim.rack",
    "dcim.device",
    "ipam.prefix",
    "ipam.vlan",
]

OBJECT_TYPES_SHARED = [
    "dcim.manufacturer",
    "dcim.devicetype",
    "dcim.devicerole",
]

# All object types the admin needs full access to
OBJECT_TYPES_ADMIN = OBJECT_TYPES_OWNED + OBJECT_TYPES_SHARED + [
    "dcim.location",
    "dcim.region",
    "dcim.sitegroup",
    "dcim.rackrole",
    "dcim.racktype",
    "dcim.platform",
    "dcim.interface",
    "dcim.consoleport",
    "dcim.powerport",
    "ipam.ipaddress",
    "ipam.vrf",
    "ipam.vlangroup",
    "users.owner",
    "users.ownergroup",
    "users.token",
    "users.user",
    "users.group",
    "users.objectpermission",
]


class NetBoxProvisioner:
    def __init__(self, url: str, token: str):
        self.url = url.rstrip("/")
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        })
        self.created_ids: dict[str, dict[str, int]] = {}

    def api(self, method: str, endpoint: str, data: dict | None = None) -> dict | list:
        url = f"{self.url}/api/{endpoint.strip('/')}/"
        resp = self.session.request(method, url, json=data)
        if resp.status_code >= 400:
            print(f"  ERROR {resp.status_code}: {method} {url}")
            print(f"  Request body: {json.dumps(data, indent=2)}")
            try:
                print(f"  Response: {json.dumps(resp.json(), indent=2)}")
            except Exception:
                print(f"  Response: {resp.text}")
            resp.raise_for_status()
        return resp.json()

    def get_or_create(self, endpoint: str, name_field: str, name_value: str, data: dict) -> dict:
        """Get existing object by name or create it."""
        url = f"{self.url}/api/{endpoint.strip('/')}/"
        resp = self.session.get(url, params={name_field: name_value})
        resp.raise_for_status()
        results = resp.json().get("results", [])
        for r in results:
            if r.get(name_field) == name_value:
                print(f"  Already exists: {name_value} (id={r['id']})")
                return r
        result = self.api("POST", endpoint, data)
        print(f"  Created: {name_value} (id={result['id']})")
        return result

    def store_id(self, category: str, name: str, obj_id: int):
        self.created_ids.setdefault(category, {})[name] = obj_id

    # ── Step 1: Groups and Users ──────────────────────────────────────

    def create_groups(self) -> dict[str, int]:
        print("\n== Step 1a: Creating Groups ==")
        group_ids = {}
        for name in ["somerset-maths", "somerset-science"]:
            obj = self.get_or_create("users/groups", "name", name, {"name": name})
            group_ids[name] = obj["id"]
            self.store_id("groups", name, obj["id"])
        return group_ids

    def create_users(self, group_ids: dict[str, int]) -> dict[str, int]:
        print("\n== Step 1b: Creating Users ==")
        user_ids = {}
        group_map = {
            "mt-maths-user": [group_ids["somerset-maths"]],
            "mt-science-user": [group_ids["somerset-science"]],
            "mt-admin": [],
        }
        for username, user_data in USERS.items():
            payload = {**user_data, "groups": group_map.get(username, [])}
            obj = self.get_or_create("users/users", "username", username, payload)
            user_ids[username] = obj["id"]
            self.store_id("users", username, obj["id"])
        return user_ids

    # ── Step 2: Owner Group and Owners ────────────────────────────────

    def create_owner_group(self) -> int:
        print("\n== Step 2a: Creating Owner Group ==")
        obj = self.get_or_create(
            "users/owner-groups", "name", "Somerset University",
            {"name": "Somerset University", "description": "Somerset University departments"},
        )
        self.store_id("owner_groups", "Somerset University", obj["id"])
        return obj["id"]

    def create_owners(
        self, owner_group_id: int, group_ids: dict[str, int], user_ids: dict[str, int]
    ) -> dict[str, int]:
        print("\n== Step 2b: Creating Owners ==")
        owners = {
            "Maths Department": {
                "name": "Maths Department",
                "group": owner_group_id,
                "description": "Somerset University Maths Department",
                "user_groups": [group_ids["somerset-maths"]],
                "users": [user_ids["mt-maths-user"]],
            },
            "Science Department": {
                "name": "Science Department",
                "group": owner_group_id,
                "description": "Somerset University Science Department",
                "user_groups": [group_ids["somerset-science"]],
                "users": [user_ids["mt-science-user"]],
            },
        }
        owner_ids = {}
        for name, payload in owners.items():
            obj = self.get_or_create("users/owners", "name", name, payload)
            owner_ids[name] = obj["id"]
            self.store_id("owners", name, obj["id"])
        return owner_ids

    # ── Step 3: Infrastructure Objects ────────────────────────────────

    def create_shared_infra(self) -> dict[str, int]:
        print("\n== Step 3a: Creating Shared Infrastructure ==")
        ids = {}

        mfr = self.get_or_create(
            "dcim/manufacturers", "name", "Somerset Labs",
            {"name": "Somerset Labs", "slug": "somerset-labs"},
        )
        ids["manufacturer"] = mfr["id"]
        self.store_id("manufacturers", "Somerset Labs", mfr["id"])

        role = self.get_or_create(
            "dcim/device-roles", "name", "Server",
            {"name": "Server", "slug": "server", "color": "0000ff", "vm_role": False},
        )
        ids["device_role"] = role["id"]
        self.store_id("device_roles", "Server", role["id"])

        dt = self.get_or_create(
            "dcim/device-types", "model", "SOM-Server-1U",
            {
                "manufacturer": ids["manufacturer"],
                "model": "SOM-Server-1U",
                "slug": "som-server-1u",
                "u_height": 1,
            },
        )
        ids["device_type"] = dt["id"]
        self.store_id("device_types", "SOM-Server-1U", dt["id"])

        return ids

    def create_department_infra(
        self, dept_name: str, owner_id: int, shared_ids: dict[str, int],
        site_name: str, rack_name: str, device_names: list[str],
        prefix: str, vlan_name: str, vlan_vid: int,
    ) -> dict[str, int | list[int]]:
        print(f"\n== Step 3b: Creating {dept_name} Infrastructure ==")
        ids: dict[str, int | list[int]] = {}

        site = self.get_or_create(
            "dcim/sites", "name", site_name,
            {
                "name": site_name,
                "slug": site_name.lower().replace(" ", "-").replace("--", "-"),
                "status": "active",
                "owner": owner_id,
            },
        )
        ids["site"] = site["id"]
        self.store_id("sites", site_name, site["id"])

        rack = self.get_or_create(
            "dcim/racks", "name", rack_name,
            {
                "name": rack_name,
                "site": site["id"],
                "status": "active",
                "u_height": 42,
                "owner": owner_id,
            },
        )
        ids["rack"] = rack["id"]
        self.store_id("racks", rack_name, rack["id"])

        device_ids = []
        for i, dev_name in enumerate(device_names):
            dev = self.get_or_create(
                "dcim/devices", "name", dev_name,
                {
                    "name": dev_name,
                    "device_type": shared_ids["device_type"],
                    "role": shared_ids["device_role"],
                    "site": site["id"],
                    "rack": rack["id"],
                    "face": "front",
                    "position": float(i + 1),
                    "status": "active",
                    "owner": owner_id,
                },
            )
            device_ids.append(dev["id"])
            self.store_id("devices", dev_name, dev["id"])
        ids["devices"] = device_ids

        pfx = self.get_or_create(
            "ipam/prefixes", "prefix", prefix,
            {
                "prefix": prefix,
                "status": "active",
                "owner": owner_id,
                "description": f"{dept_name} network",
            },
        )
        ids["prefix"] = pfx["id"]
        self.store_id("prefixes", prefix, pfx["id"])

        vlan = self.get_or_create(
            "ipam/vlans", "name", vlan_name,
            {
                "name": vlan_name,
                "vid": vlan_vid,
                "status": "active",
                "owner": owner_id,
                "description": f"{dept_name} data VLAN",
            },
        )
        ids["vlan"] = vlan["id"]
        self.store_id("vlans", vlan_name, vlan["id"])

        return ids

    # ── Step 4: Object Permissions ────────────────────────────────────

    def create_permissions(
        self, group_ids: dict[str, int], user_ids: dict[str, int]
    ):
        print("\n== Step 4: Creating Object Permissions ==")

        dept_groups = [group_ids["somerset-maths"], group_ids["somerset-science"]]
        owner_constraint = [
            {"owner__users": "$user"},
            {"owner__user_groups__user": "$user"},
        ]

        self.get_or_create(
            "users/permissions", "name", "MT - View Own Objects",
            {
                "name": "MT - View Own Objects",
                "description": "Department users can view objects they own",
                "enabled": True,
                "object_types": OBJECT_TYPES_OWNED,
                "actions": ["view"],
                "constraints": owner_constraint,
                "groups": dept_groups,
                "users": [],
            },
        )

        self.get_or_create(
            "users/permissions", "name", "MT - Modify Own Objects",
            {
                "name": "MT - Modify Own Objects",
                "description": "Department users can change/delete objects they own",
                "enabled": True,
                "object_types": OBJECT_TYPES_OWNED,
                "actions": ["change", "delete"],
                "constraints": owner_constraint,
                "groups": dept_groups,
                "users": [],
            },
        )

        self.get_or_create(
            "users/permissions", "name", "MT - Create Own Objects",
            {
                "name": "MT - Create Own Objects",
                "description": "Department users can add objects assigned to their owner",
                "enabled": True,
                "object_types": OBJECT_TYPES_OWNED,
                "actions": ["add"],
                "constraints": owner_constraint,
                "groups": dept_groups,
                "users": [],
            },
        )

        self.get_or_create(
            "users/permissions", "name", "MT - View Shared Infrastructure",
            {
                "name": "MT - View Shared Infrastructure",
                "description": "Department users can view shared object types (manufacturers, device types, roles)",
                "enabled": True,
                "object_types": OBJECT_TYPES_SHARED,
                "actions": ["view"],
                "constraints": None,
                "groups": dept_groups,
                "users": [],
            },
        )

        self.get_or_create(
            "users/permissions", "name", "MT - View Own Owner",
            {
                "name": "MT - View Own Owner",
                "description": "Department users can view their own Owner object (for selection in forms/API)",
                "enabled": True,
                "object_types": ["users.owner"],
                "actions": ["view"],
                "constraints": [
                    {"users": "$user"},
                    {"user_groups__user": "$user"},
                ],
                "groups": dept_groups,
                "users": [],
            },
        )

        self.get_or_create(
            "users/permissions", "name", "MT - View Owner Groups",
            {
                "name": "MT - View Owner Groups",
                "description": "Department users can view owner groups (for navigation)",
                "enabled": True,
                "object_types": ["users.ownergroup"],
                "actions": ["view"],
                "constraints": None,
                "groups": dept_groups,
                "users": [],
            },
        )

        self.get_or_create(
            "users/permissions", "name", "MT - Admin Full Access",
            {
                "name": "MT - Admin Full Access",
                "description": "Admin has unrestricted access to all object types",
                "enabled": True,
                "object_types": OBJECT_TYPES_ADMIN,
                "actions": ["view", "add", "change", "delete"],
                "constraints": None,
                "users": [user_ids["mt-admin"]],
                "groups": [],
            },
        )

    # ── Step 5: API Tokens ────────────────────────────────────────────

    @staticmethod
    def _generate_token_plaintext(length: int = 40) -> str:
        alphabet = string.ascii_letters + string.digits
        return "".join(secrets.choice(alphabet) for _ in range(length))

    def create_tokens(self, user_ids: dict[str, int]) -> dict[str, str]:
        print("\n== Step 5: Creating API Tokens ==")
        tokens = {}
        for username, uid in user_ids.items():
            token_desc = f"mt-token-{username}"
            url = f"{self.url}/api/users/tokens/"
            resp = self.session.get(url, params={"user_id": uid, "description": token_desc})
            resp.raise_for_status()
            existing = resp.json().get("results", [])
            matching = [t for t in existing if t.get("description") == token_desc]
            if matching:
                # v2 token plaintext cannot be recovered; delete and recreate
                old_id = matching[0]["id"]
                print(f"  Deleting stale token for {username} (id={old_id})")
                del_url = f"{self.url}/api/users/tokens/{old_id}/"
                self.session.delete(del_url).raise_for_status()

            plaintext = self._generate_token_plaintext()
            result = self.api("POST", "users/tokens", {
                "user": uid,
                "token": plaintext,
                "description": token_desc,
                "write_enabled": True,
            })
            key = result.get("key", "")
            bearer_token = f"nbt_{key}.{plaintext}"
            print(f"  Created token for {username}: {bearer_token}")
            tokens[username] = bearer_token
            self.store_id("tokens", username, result["id"])
        return tokens

    # ── Run All ───────────────────────────────────────────────────────

    def run(self):
        print(f"Provisioning NetBox at {self.url}")
        print("=" * 60)

        group_ids = self.create_groups()
        user_ids = self.create_users(group_ids)
        owner_group_id = self.create_owner_group()
        owner_ids = self.create_owners(owner_group_id, group_ids, user_ids)

        shared_ids = self.create_shared_infra()

        maths_ids = self.create_department_infra(
            dept_name="Maths Department",
            owner_id=owner_ids["Maths Department"],
            shared_ids=shared_ids,
            site_name="Somerset Uni - Maths Building",
            rack_name="MATHS-RACK-01",
            device_names=["maths-server-01", "maths-server-02"],
            prefix="10.10.0.0/24",
            vlan_name="MATHS-DATA",
            vlan_vid=100,
        )

        science_ids = self.create_department_infra(
            dept_name="Science Department",
            owner_id=owner_ids["Science Department"],
            shared_ids=shared_ids,
            site_name="Somerset Uni - Science Building",
            rack_name="SCI-RACK-01",
            device_names=["science-server-01", "science-server-02"],
            prefix="10.20.0.0/24",
            vlan_name="SCI-DATA",
            vlan_vid=200,
        )

        self.create_permissions(group_ids, user_ids)
        tokens = self.create_tokens(user_ids)

        print("\n" + "=" * 60)
        print("PROVISIONING COMPLETE")
        print("=" * 60)

        state = {
            "netbox_url": self.url,
            "group_ids": group_ids,
            "user_ids": user_ids,
            "owner_group_id": owner_group_id,
            "owner_ids": owner_ids,
            "shared_ids": shared_ids,
            "maths_ids": maths_ids,
            "science_ids": science_ids,
            "tokens": tokens,
            "all_created_ids": self.created_ids,
        }
        with open("state.json", "w") as f:
            json.dump(state, f, indent=2)
        print("\nState saved to state.json")

        print("\n── User Credentials ──")
        for username, data in USERS.items():
            token = tokens.get(username, "N/A")
            print(f"  {username}: password={data['password']}  token={token}")

        return state


if __name__ == "__main__":
    try:
        provisioner = NetBoxProvisioner(NETBOX_URL, ADMIN_TOKEN)
        provisioner.run()
    except requests.HTTPError as e:
        print(f"\nFATAL: HTTP error during provisioning: {e}", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"\nFATAL: {e}", file=sys.stderr)
        raise
