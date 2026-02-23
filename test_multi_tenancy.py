#!/usr/bin/env python3
"""
Multi-tenancy test suite for NetBox 4.5.2 Owner-based access control.

Loads state.json (produced by provision.py) and runs a battery of tests
proving that:
  - Department users can only view their own objects
  - Department users can only modify their own objects
  - Department users cannot create objects owned by other departments
  - The admin user has unrestricted access
"""

import json
import os
import sys
from pathlib import Path

import requests

NETBOX_URL = os.environ.get("NETBOX_URL", "https://your-instance.cloud.netboxapp.com")


class TestResult:
    def __init__(self):
        self.passed = 0
        self.failed = 0
        self.errors: list[str] = []

    def ok(self, name: str):
        self.passed += 1
        print(f"  PASS: {name}")

    def fail(self, name: str, detail: str = ""):
        self.failed += 1
        msg = f"  FAIL: {name}"
        if detail:
            msg += f" -- {detail}"
        print(msg)
        self.errors.append(msg)

    def summary(self):
        total = self.passed + self.failed
        print(f"\n{'=' * 60}")
        print(f"RESULTS: {self.passed}/{total} passed, {self.failed}/{total} failed")
        if self.errors:
            print("\nFailures:")
            for e in self.errors:
                print(f"  {e}")
        print("=" * 60)
        return self.failed == 0


def api_session(token: str) -> requests.Session:
    s = requests.Session()
    s.headers.update({
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    })
    return s


def get_list(session: requests.Session, endpoint: str, params: dict | None = None) -> tuple[int, list]:
    url = f"{NETBOX_URL}/api/{endpoint.strip('/')}/"
    resp = session.get(url, params=params or {})
    if resp.status_code == 403:
        return 403, []
    resp.raise_for_status()
    data = resp.json()
    return resp.status_code, data.get("results", [])


def patch_object(session: requests.Session, endpoint: str, obj_id: int, data: dict) -> int:
    url = f"{NETBOX_URL}/api/{endpoint.strip('/')}/{obj_id}/"
    resp = session.patch(url, json=data)
    return resp.status_code


def post_object(session: requests.Session, endpoint: str, data: dict) -> tuple[int, dict]:
    url = f"{NETBOX_URL}/api/{endpoint.strip('/')}/"
    resp = session.post(url, json=data)
    try:
        body = resp.json()
    except Exception:
        body = {}
    return resp.status_code, body


def delete_object(session: requests.Session, endpoint: str, obj_id: int) -> int:
    url = f"{NETBOX_URL}/api/{endpoint.strip('/')}/{obj_id}/"
    resp = session.delete(url)
    return resp.status_code


def load_state() -> dict:
    state_path = Path(__file__).parent / "state.json"
    if not state_path.exists():
        print("ERROR: state.json not found. Run provision.py first.", file=sys.stderr)
        sys.exit(1)
    with open(state_path) as f:
        return json.load(f)


# ── Test Functions ────────────────────────────────────────────────────


def test_view_isolation(state: dict, results: TestResult):
    """Tests 1-3: Each department user sees only their own objects; admin sees all."""
    print("\n── View Isolation Tests ──")

    maths_session = api_session(state["tokens"]["mt-maths-user"])
    science_session = api_session(state["tokens"]["mt-science-user"])
    admin_session = api_session(state["tokens"]["mt-admin"])

    endpoints = {
        "sites": ("dcim/sites", "name"),
        "racks": ("dcim/racks", "name"),
        "devices": ("dcim/devices", "name"),
        "prefixes": ("ipam/prefixes", "prefix"),
        "vlans": ("ipam/vlans", "name"),
    }

    maths_expected = {
        "sites": ["Somerset Uni - Maths Building"],
        "racks": ["MATHS-RACK-01"],
        "devices": ["maths-server-01", "maths-server-02"],
        "prefixes": ["10.10.0.0/24"],
        "vlans": ["MATHS-DATA"],
    }

    science_expected = {
        "sites": ["Somerset Uni - Science Building"],
        "racks": ["SCI-RACK-01"],
        "devices": ["science-server-01", "science-server-02"],
        "prefixes": ["10.20.0.0/24"],
        "vlans": ["SCI-DATA"],
    }

    for obj_type, (endpoint, name_field) in endpoints.items():
        # Maths user should see only maths objects
        status, maths_results = get_list(maths_session, endpoint)
        maths_names = [r[name_field] for r in maths_results]
        expected_names = maths_expected[obj_type]
        if set(expected_names).issubset(set(maths_names)):
            # Also check that science objects are NOT visible
            sci_names = science_expected[obj_type]
            if any(n in maths_names for n in sci_names):
                results.fail(
                    f"Maths user {obj_type} isolation",
                    f"Science {obj_type} visible to maths user: {maths_names}",
                )
            else:
                results.ok(f"Maths user sees only maths {obj_type}")
        else:
            results.fail(
                f"Maths user {obj_type} visibility",
                f"Expected {expected_names}, got {maths_names}",
            )

        # Science user should see only science objects
        status, science_results = get_list(science_session, endpoint)
        science_names = [r[name_field] for r in science_results]
        expected_names = science_expected[obj_type]
        if set(expected_names).issubset(set(science_names)):
            math_names = maths_expected[obj_type]
            if any(n in science_names for n in math_names):
                results.fail(
                    f"Science user {obj_type} isolation",
                    f"Maths {obj_type} visible to science user: {science_names}",
                )
            else:
                results.ok(f"Science user sees only science {obj_type}")
        else:
            results.fail(
                f"Science user {obj_type} visibility",
                f"Expected {expected_names}, got {science_names}",
            )

        # Admin should see all objects from both departments
        status, admin_results = get_list(admin_session, endpoint)
        admin_names = [r[name_field] for r in admin_results]
        all_expected = maths_expected[obj_type] + science_expected[obj_type]
        if set(all_expected).issubset(set(admin_names)):
            results.ok(f"Admin sees all {obj_type}")
        else:
            missing = set(all_expected) - set(admin_names)
            results.fail(f"Admin {obj_type} visibility", f"Missing: {missing}")


def test_owner_visibility(state: dict, results: TestResult):
    """Each department user can see their own Owner but not the other's."""
    print("\n── Owner Visibility Tests ──")

    maths_session = api_session(state["tokens"]["mt-maths-user"])
    science_session = api_session(state["tokens"]["mt-science-user"])
    admin_session = api_session(state["tokens"]["mt-admin"])

    # Maths user sees only Maths Department owner
    status, owners = get_list(maths_session, "users/owners")
    owner_names = [o["name"] for o in owners]
    if "Maths Department" in owner_names and "Science Department" not in owner_names:
        results.ok("Maths user sees only Maths Department owner")
    else:
        results.fail("Maths user owner visibility", f"Got {owner_names}")

    # Science user sees only Science Department owner
    status, owners = get_list(science_session, "users/owners")
    owner_names = [o["name"] for o in owners]
    if "Science Department" in owner_names and "Maths Department" not in owner_names:
        results.ok("Science user sees only Science Department owner")
    else:
        results.fail("Science user owner visibility", f"Got {owner_names}")

    # Admin sees both owners
    status, owners = get_list(admin_session, "users/owners")
    owner_names = [o["name"] for o in owners]
    if "Maths Department" in owner_names and "Science Department" in owner_names:
        results.ok("Admin sees both owners")
    else:
        results.fail("Admin owner visibility", f"Got {owner_names}")


def test_view_shared_infra(state: dict, results: TestResult):
    """Both department users can view shared infra (manufacturers, device types, roles)."""
    print("\n── Shared Infrastructure View Tests ──")

    maths_session = api_session(state["tokens"]["mt-maths-user"])
    science_session = api_session(state["tokens"]["mt-science-user"])

    for label, session in [("Maths", maths_session), ("Science", science_session)]:
        status, mfrs = get_list(session, "dcim/manufacturers")
        mfr_names = [r["name"] for r in mfrs]
        if "Somerset Labs" in mfr_names:
            results.ok(f"{label} user can view manufacturers")
        else:
            results.fail(f"{label} user manufacturer visibility", f"Got {mfr_names}")

        status, dts = get_list(session, "dcim/device-types")
        dt_models = [r["model"] for r in dts]
        if "SOM-Server-1U" in dt_models:
            results.ok(f"{label} user can view device types")
        else:
            results.fail(f"{label} user device type visibility", f"Got {dt_models}")

        status, roles = get_list(session, "dcim/device-roles")
        role_names = [r["name"] for r in roles]
        if "Server" in role_names:
            results.ok(f"{label} user can view device roles")
        else:
            results.fail(f"{label} user device role visibility", f"Got {role_names}")


def test_modify_own_objects(state: dict, results: TestResult):
    """Tests 4-5: Users can modify objects they own."""
    print("\n── Modify Own Objects Tests ──")

    maths_session = api_session(state["tokens"]["mt-maths-user"])
    science_session = api_session(state["tokens"]["mt-science-user"])

    maths_dev_id = state["all_created_ids"]["devices"]["maths-server-01"]
    science_dev_id = state["all_created_ids"]["devices"]["science-server-01"]

    # Maths user modifies their own device
    status = patch_object(maths_session, "dcim/devices", maths_dev_id, {
        "comments": "Updated by maths user - multi-tenancy test",
    })
    if status == 200:
        results.ok("Maths user can modify maths-server-01")
    else:
        results.fail("Maths user modify own device", f"Status {status}")

    # Science user modifies their own device
    status = patch_object(science_session, "dcim/devices", science_dev_id, {
        "comments": "Updated by science user - multi-tenancy test",
    })
    if status == 200:
        results.ok("Science user can modify science-server-01")
    else:
        results.fail("Science user modify own device", f"Status {status}")


def test_cross_department_modify(state: dict, results: TestResult):
    """Tests 6-7: Users cannot modify objects owned by the other department."""
    print("\n── Cross-Department Modification Tests ──")

    maths_session = api_session(state["tokens"]["mt-maths-user"])
    science_session = api_session(state["tokens"]["mt-science-user"])

    maths_dev_id = state["all_created_ids"]["devices"]["maths-server-01"]
    science_dev_id = state["all_created_ids"]["devices"]["science-server-01"]

    # Maths user tries to modify science device
    status = patch_object(maths_session, "dcim/devices", science_dev_id, {
        "comments": "SHOULD NOT SUCCEED - maths editing science",
    })
    if status == 403 or status == 404:
        results.ok("Maths user blocked from modifying science-server-01")
    else:
        results.fail(
            "Maths user cross-dept modify",
            f"Expected 403/404, got {status}",
        )

    # Science user tries to modify maths device
    status = patch_object(science_session, "dcim/devices", maths_dev_id, {
        "comments": "SHOULD NOT SUCCEED - science editing maths",
    })
    if status == 403 or status == 404:
        results.ok("Science user blocked from modifying maths-server-01")
    else:
        results.fail(
            "Science user cross-dept modify",
            f"Expected 403/404, got {status}",
        )

    # Also test cross-dept modification of sites
    maths_site_id = state["all_created_ids"]["sites"]["Somerset Uni - Maths Building"]
    science_site_id = state["all_created_ids"]["sites"]["Somerset Uni - Science Building"]

    status = patch_object(maths_session, "dcim/sites", science_site_id, {
        "comments": "SHOULD NOT SUCCEED",
    })
    if status == 403 or status == 404:
        results.ok("Maths user blocked from modifying Science site")
    else:
        results.fail("Maths user cross-dept site modify", f"Expected 403/404, got {status}")

    status = patch_object(science_session, "dcim/sites", maths_site_id, {
        "comments": "SHOULD NOT SUCCEED",
    })
    if status == 403 or status == 404:
        results.ok("Science user blocked from modifying Maths site")
    else:
        results.fail("Science user cross-dept site modify", f"Expected 403/404, got {status}")


def test_create_restrictions(state: dict, results: TestResult):
    """Tests 8-11: Users can create objects only with their own owner."""
    print("\n── Create Restriction Tests ──")

    maths_session = api_session(state["tokens"]["mt-maths-user"])
    science_session = api_session(state["tokens"]["mt-science-user"])

    maths_owner_id = state["owner_ids"]["Maths Department"]
    science_owner_id = state["owner_ids"]["Science Department"]
    maths_site_id = state["all_created_ids"]["sites"]["Somerset Uni - Maths Building"]
    science_site_id = state["all_created_ids"]["sites"]["Somerset Uni - Science Building"]

    cleanup_ids = []

    # Maths user creates a VLAN with maths owner (should succeed)
    status, body = post_object(maths_session, "ipam/vlans", {
        "name": "MATHS-TEST-VLAN",
        "vid": 901,
        "status": "active",
        "owner": maths_owner_id,
    })
    if status == 201:
        results.ok("Maths user can create VLAN with Maths owner")
        cleanup_ids.append(("ipam/vlans", body["id"]))
    else:
        results.fail("Maths user create own VLAN", f"Status {status}: {body}")

    # Maths user tries to create a VLAN with science owner (should fail)
    status, body = post_object(maths_session, "ipam/vlans", {
        "name": "MATHS-BAD-VLAN",
        "vid": 902,
        "status": "active",
        "owner": science_owner_id,
    })
    if status == 403:
        results.ok("Maths user blocked from creating VLAN with Science owner")
    else:
        results.fail("Maths user cross-dept VLAN create", f"Expected 403, got {status}")
        if status == 201:
            cleanup_ids.append(("ipam/vlans", body["id"]))

    # Science user creates a VLAN with science owner (should succeed)
    status, body = post_object(science_session, "ipam/vlans", {
        "name": "SCI-TEST-VLAN",
        "vid": 903,
        "status": "active",
        "owner": science_owner_id,
    })
    if status == 201:
        results.ok("Science user can create VLAN with Science owner")
        cleanup_ids.append(("ipam/vlans", body["id"]))
    else:
        results.fail("Science user create own VLAN", f"Status {status}: {body}")

    # Science user tries to create a VLAN with maths owner (should fail)
    status, body = post_object(science_session, "ipam/vlans", {
        "name": "SCI-BAD-VLAN",
        "vid": 904,
        "status": "active",
        "owner": maths_owner_id,
    })
    if status == 403:
        results.ok("Science user blocked from creating VLAN with Maths owner")
    else:
        results.fail("Science user cross-dept VLAN create", f"Expected 403, got {status}")
        if status == 201:
            cleanup_ids.append(("ipam/vlans", body["id"]))

    # Clean up test-created objects using admin token
    admin_session = api_session(state["tokens"]["mt-admin"])
    for endpoint, obj_id in cleanup_ids:
        delete_object(admin_session, endpoint, obj_id)


def test_admin_full_access(state: dict, results: TestResult):
    """Test 12: Admin can view, modify, and create across both departments."""
    print("\n── Admin Full Access Tests ──")

    admin_session = api_session(state["tokens"]["mt-admin"])
    maths_dev_id = state["all_created_ids"]["devices"]["maths-server-02"]
    science_dev_id = state["all_created_ids"]["devices"]["science-server-02"]
    maths_owner_id = state["owner_ids"]["Maths Department"]
    science_owner_id = state["owner_ids"]["Science Department"]

    # Admin modifies maths device
    status = patch_object(admin_session, "dcim/devices", maths_dev_id, {
        "comments": "Admin update on maths device",
    })
    if status == 200:
        results.ok("Admin can modify maths-server-02")
    else:
        results.fail("Admin modify maths device", f"Status {status}")

    # Admin modifies science device
    status = patch_object(admin_session, "dcim/devices", science_dev_id, {
        "comments": "Admin update on science device",
    })
    if status == 200:
        results.ok("Admin can modify science-server-02")
    else:
        results.fail("Admin modify science device", f"Status {status}")

    # Admin creates a VLAN in maths department
    status, body = post_object(admin_session, "ipam/vlans", {
        "name": "ADMIN-MATHS-VLAN",
        "vid": 910,
        "status": "active",
        "owner": maths_owner_id,
    })
    if status == 201:
        results.ok("Admin can create VLAN with Maths owner")
        delete_object(admin_session, "ipam/vlans", body["id"])
    else:
        results.fail("Admin create maths VLAN", f"Status {status}: {body}")

    # Admin creates a VLAN in science department
    status, body = post_object(admin_session, "ipam/vlans", {
        "name": "ADMIN-SCI-VLAN",
        "vid": 911,
        "status": "active",
        "owner": science_owner_id,
    })
    if status == 201:
        results.ok("Admin can create VLAN with Science owner")
        delete_object(admin_session, "ipam/vlans", body["id"])
    else:
        results.fail("Admin create science VLAN", f"Status {status}: {body}")


def test_no_owner_create_blocked(state: dict, results: TestResult):
    """Dept users cannot create objects without setting an owner (constraint won't match null)."""
    print("\n── No-Owner Create Restriction Tests ──")

    maths_session = api_session(state["tokens"]["mt-maths-user"])
    admin_session = api_session(state["tokens"]["mt-admin"])

    status, body = post_object(maths_session, "ipam/vlans", {
        "name": "ORPHAN-VLAN",
        "vid": 999,
        "status": "active",
    })
    if status == 403:
        results.ok("Maths user blocked from creating VLAN without owner")
    else:
        results.fail("No-owner create restriction", f"Expected 403, got {status}")
        if status == 201:
            delete_object(admin_session, "ipam/vlans", body["id"])


def test_delete_restrictions(state: dict, results: TestResult):
    """Users can delete their own objects but not the other department's."""
    print("\n── Delete Restriction Tests ──")

    maths_session = api_session(state["tokens"]["mt-maths-user"])
    science_session = api_session(state["tokens"]["mt-science-user"])
    admin_session = api_session(state["tokens"]["mt-admin"])

    maths_owner_id = state["owner_ids"]["Maths Department"]
    science_owner_id = state["owner_ids"]["Science Department"]

    # Create a temporary VLAN for each department, then test deletion
    _, maths_vlan = post_object(admin_session, "ipam/vlans", {
        "name": "DEL-TEST-MATHS", "vid": 950, "status": "active", "owner": maths_owner_id,
    })
    _, science_vlan = post_object(admin_session, "ipam/vlans", {
        "name": "DEL-TEST-SCI", "vid": 951, "status": "active", "owner": science_owner_id,
    })

    maths_vlan_id = maths_vlan.get("id")
    science_vlan_id = science_vlan.get("id")

    if not maths_vlan_id or not science_vlan_id:
        results.fail("Delete test setup", "Could not create temp VLANs")
        return

    # Science user tries to delete maths VLAN
    status = delete_object(science_session, "ipam/vlans", maths_vlan_id)
    if status == 403 or status == 404:
        results.ok("Science user blocked from deleting Maths VLAN")
    else:
        results.fail("Science cross-dept delete", f"Expected 403/404, got {status}")

    # Maths user tries to delete science VLAN
    status = delete_object(maths_session, "ipam/vlans", science_vlan_id)
    if status == 403 or status == 404:
        results.ok("Maths user blocked from deleting Science VLAN")
    else:
        results.fail("Maths cross-dept delete", f"Expected 403/404, got {status}")

    # Maths user deletes own VLAN
    status = delete_object(maths_session, "ipam/vlans", maths_vlan_id)
    if status == 204:
        results.ok("Maths user can delete own VLAN")
    else:
        results.fail("Maths own delete", f"Expected 204, got {status}")
        delete_object(admin_session, "ipam/vlans", maths_vlan_id)

    # Science user deletes own VLAN
    status = delete_object(science_session, "ipam/vlans", science_vlan_id)
    if status == 204:
        results.ok("Science user can delete own VLAN")
    else:
        results.fail("Science own delete", f"Expected 204, got {status}")
        delete_object(admin_session, "ipam/vlans", science_vlan_id)


# ── Main ──────────────────────────────────────────────────────────────


def main():
    state = load_state()
    results = TestResult()

    print(f"Testing NetBox multi-tenancy at {NETBOX_URL}")
    print("=" * 60)

    test_view_isolation(state, results)
    test_owner_visibility(state, results)
    test_view_shared_infra(state, results)
    test_modify_own_objects(state, results)
    test_cross_department_modify(state, results)
    test_create_restrictions(state, results)
    test_admin_full_access(state, results)
    test_no_owner_create_blocked(state, results)
    test_delete_restrictions(state, results)

    all_passed = results.summary()
    sys.exit(0 if all_passed else 1)


if __name__ == "__main__":
    main()
