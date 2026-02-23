# NetBox 4.5.2 Multi-Tenancy Owner Test Suite

Tests the **Owner-based multi-tenancy** feature introduced in NetBox 4.5. Provisions two
departments within Somerset University (Maths and Science), each with isolated infrastructure,
and verifies that owner-constrained permissions enforce proper access control.

## Configuration

All scripts read connection details from environment variables:

| Variable | Description | Example |
|----------|-------------|---------|
| `NETBOX_URL` | Full URL to your NetBox instance | `https://your-instance.cloud.netboxapp.com` |
| `NETBOX_TOKEN` | Admin API token (v2 Bearer format) | `nbt_XXXX.YYYYYYYYYYYYYYYY` |

## Test Users and Credentials

These users are created by `provision.py`:

| Username | Password | Role | Group |
|----------|----------|------|-------|
| `mt-admin` | `MTAdmin2026!` | Admin | (none) |
| `mt-maths-user` | `MTMaths2026!` | Dept User | `somerset-maths` |
| `mt-science-user` | `MTScience2026!` | Dept User | `somerset-science` |

API tokens (v2 Bearer format) are generated for each user during provisioning and saved
to `state.json`. They are printed to the console and used by the test suite automatically.

## Prerequisites

### Install uv (Python package manager)

This project uses [uv](https://docs.astral.sh/uv/) to manage the Python virtual environment
and dependencies. If you don't have it installed:

```bash
# macOS (via Homebrew)
brew install uv

# macOS / Linux (standalone installer)
curl -LsSf https://astral.sh/uv/install.sh | sh

# Verify installation
uv --version
```

`uv` will automatically create a virtual environment and install dependencies when you
run `uv sync`. Python 3.12+ is required and `uv` will download it if needed.

## Quick Start

```bash
# Set up virtual environment and install dependencies
uv sync

# Configure your NetBox connection
export NETBOX_URL="https://your-instance.cloud.netboxapp.com"
export NETBOX_TOKEN="nbt_XXXX.YYYYYYYYYYYYYYYY"

# Step 1: Provision all objects in NetBox
uv run python provision.py

# Step 2: Run the multi-tenancy test suite
uv run python test_multi_tenancy.py

# Step 3: (Optional) Clean up all created objects
uv run python cleanup.py
```

## What Gets Provisioned

### Owner Structure

```
Somerset University (Owner Group)
├── Maths Department (Owner)
│   ├── Group: somerset-maths
│   └── User: mt-maths-user
└── Science Department (Owner)
    ├── Group: somerset-science
    └── User: mt-science-user
```

### Infrastructure Objects

**Shared (no owner):**
- Manufacturer: `Somerset Labs`
- Device Type: `SOM-Server-1U`
- Device Role: `Server`

**Maths Department (owner = Maths Department):**
- Site: `Somerset Uni - Maths Building`
- Rack: `MATHS-RACK-01`
- Devices: `maths-server-01`, `maths-server-02`
- Prefix: `10.10.0.0/24`
- VLAN: `MATHS-DATA` (vid 100)

**Science Department (owner = Science Department):**
- Site: `Somerset Uni - Science Building`
- Rack: `SCI-RACK-01`
- Devices: `science-server-01`, `science-server-02`
- Prefix: `10.20.0.0/24`
- VLAN: `SCI-DATA` (vid 200)

### Permissions

| Permission Name | Actions | Constraint | Assigned To |
|----------------|---------|------------|-------------|
| MT - View Own Objects | view | `owner__users = $user` OR `owner__user_groups__user = $user` | Both dept groups |
| MT - Modify Own Objects | change, delete | Same owner constraint | Both dept groups |
| MT - Create Own Objects | add | Same owner constraint | Both dept groups |
| MT - View Shared Infrastructure | view | (none) | Both dept groups |
| MT - Admin Full Access | view, add, change, delete | (none) | mt-admin user |

The `$user` token is dynamically replaced by NetBox with the current user's ID at query
time, enabling automatic permission resolution based on owner membership.

## Test Coverage

The test suite (`test_multi_tenancy.py`) runs the following checks:

### View Isolation (10 tests)
- Maths user sees only Maths sites, racks, devices, prefixes, VLANs
- Science user sees only Science sites, racks, devices, prefixes, VLANs
- Admin sees all objects from both departments

### Shared Infrastructure Visibility (6 tests)
- Both department users can view manufacturers, device types, and device roles

### Modify Own Objects (2 tests)
- Maths user can update their own device
- Science user can update their own device

### Cross-Department Modification Blocked (4 tests)
- Maths user gets 403/404 modifying Science devices and sites
- Science user gets 403/404 modifying Maths devices and sites

### Create Restrictions (4 tests)
- Maths user can create a VLAN with Maths owner
- Maths user gets 403 creating a VLAN with Science owner
- Science user can create a VLAN with Science owner
- Science user gets 403 creating a VLAN with Maths owner

### No-Owner Create Blocked (1 test)
- Department user cannot create objects without setting an owner

### Delete Restrictions (4 tests)
- Users can delete their own objects
- Users cannot delete other departments' objects

### Admin Full Access (4 tests)
- Admin can modify devices in both departments
- Admin can create VLANs in both departments

## How Owner-Based Multi-Tenancy Works

NetBox 4.5 introduced the **Owner** model (`/api/users/owners/`). An Owner represents a
set of users and/or groups responsible for a collection of objects.

The multi-tenancy pattern works as follows:

1. **Create Owners** for each team/department, assigning the relevant users and groups
2. **Assign owners to objects** via the `owner` field on sites, devices, racks, etc.
3. **Create Object Permissions** with the constraint `{"owner__users": "$user"}` which
   dynamically matches objects where the current user is a member of the object's Owner
4. The constraint `{"owner__user_groups__user": "$user"}` extends this to also match
   through group membership on the Owner

This is documented in the [NetBox 4.5 Owner blog post](https://netboxlabs.com/blog/netbox-object-owner-functionality/).

## Test Results (40/40 passed)

```
── View Isolation Tests ──
  PASS: Maths user sees only maths sites
  PASS: Science user sees only science sites
  PASS: Admin sees all sites
  PASS: Maths user sees only maths racks
  PASS: Science user sees only science racks
  PASS: Admin sees all racks
  PASS: Maths user sees only maths devices
  PASS: Science user sees only science devices
  PASS: Admin sees all devices
  PASS: Maths user sees only maths prefixes
  PASS: Science user sees only science prefixes
  PASS: Admin sees all prefixes
  PASS: Maths user sees only maths vlans
  PASS: Science user sees only science vlans
  PASS: Admin sees all vlans

── Shared Infrastructure View Tests ──
  PASS: Maths user can view manufacturers
  PASS: Maths user can view device types
  PASS: Maths user can view device roles
  PASS: Science user can view manufacturers
  PASS: Science user can view device types
  PASS: Science user can view device roles

── Modify Own Objects Tests ──
  PASS: Maths user can modify maths-server-01
  PASS: Science user can modify science-server-01

── Cross-Department Modification Tests ──
  PASS: Maths user blocked from modifying science-server-01
  PASS: Science user blocked from modifying maths-server-01
  PASS: Maths user blocked from modifying Science site
  PASS: Science user blocked from modifying Maths site

── Create Restriction Tests ──
  PASS: Maths user can create VLAN with Maths owner
  PASS: Maths user blocked from creating VLAN with Science owner
  PASS: Science user can create VLAN with Science owner
  PASS: Science user blocked from creating VLAN with Maths owner

── Admin Full Access Tests ──
  PASS: Admin can modify maths-server-02
  PASS: Admin can modify science-server-02
  PASS: Admin can create VLAN with Maths owner
  PASS: Admin can create VLAN with Science owner

── No-Owner Create Restriction Tests ──
  PASS: Maths user blocked from creating VLAN without owner

── Delete Restriction Tests ──
  PASS: Science user blocked from deleting Maths VLAN
  PASS: Maths user blocked from deleting Science VLAN
  PASS: Maths user can delete own VLAN
  PASS: Science user can delete own VLAN
```

## Known Limitations

### 1. Ownership is Not Tenancy
The `owner` field tracks **internal responsibility** (who manages the object), not
**tenancy** (which customer/tenant the object serves). Both fields exist independently
on most objects and serve different purposes. Owner-based multi-tenancy is a permissions
pattern, not a built-in multi-tenant architecture.

### 2. View Restriction Hides Unowned Objects
With owner-constrained view permissions (`{"owner__users": "$user"}`), objects that have
`owner=null` become invisible to constrained users. Any pre-existing or unowned objects
will not appear in filtered views. This is by design but can be surprising.

### 3. Shared Infrastructure Requires Separate Permissions
Organizational objects like Manufacturers, Device Types, and Device Roles are needed by
all users to create devices. These must have a separate unconstrained view permission, or
department users will not be able to reference them when creating objects.

### 4. Component-Level Ownership is Not Inherited
Device components (interfaces, power ports, console ports) have their own `owner` field
via `ComponentModel`. Ownership is **not** automatically inherited from the parent device.
If component-level access control is needed, owners must be assigned to components
individually, or a separate permission strategy is needed.

### 5. Creating Objects Requires Explicit Owner Assignment
With the add-action owner constraint, users **must** set the `owner` field when creating
objects. Attempting to create an object without an owner will be rejected (403) because
the constraint cannot match a null owner against the `$user` token.

### 6. No Hierarchical Ownership
Owner Groups are purely for organizational categorization. They do not cascade permissions
or create parent-child ownership relationships. Each Owner is independent.

### 7. Owner Field Uses `on_delete=PROTECT`
An Owner cannot be deleted while objects are still assigned to it. All owned objects must
be reassigned or deleted first.

### 8. No Row-Level Security on the Database
Owner-based permissions operate at the Django/API layer, not at the database level. Direct
database access bypasses all owner constraints. This is consistent with all NetBox
permissions.

### 9. API Token Scope
API tokens inherit the permissions of the user they belong to. There is no way to further
restrict a token's scope beyond the user's permission set.

### 10. NetBox Cloud Web UI Login Requires SSO
On NetBox Cloud managed instances, the web UI login uses SSO via the NetBox Labs Console
(`nbc_auth_extensions` plugin). Users created via the API have valid local Django passwords
that work for **API authentication** (e.g., the `/api/users/tokens/provision/` endpoint),
but **cannot log in to the web UI** using those passwords. To test multi-tenancy via the
web UI, users must be invited through the NetBox Labs Console. API-based testing (as
performed by this test suite) is not affected by this limitation.
