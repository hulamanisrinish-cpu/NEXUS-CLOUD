"""RBAC catalogue: the single source of truth for roles and permissions."""

from __future__ import annotations

SUPER_ADMIN = "super_admin"
ORG_OWNER = "org_owner"
ORG_ADMIN = "org_admin"
INFRA_OPERATOR = "infra_operator"
VIEWER = "viewer"

ROLE_DEFINITIONS: dict[str, dict] = {
    SUPER_ADMIN: {
        "name": "Super Administrator",
        "description": "Platform operator. Can access every organization.",
        "rank": 100,
        "permissions": ["*"],
    },
    ORG_OWNER: {
        "name": "Organization Owner",
        "description": "Full control over an organization, including membership and quotas.",
        "rank": 40,
        "permissions": [
            "org:read",
            "org:manage",
            "member:read",
            "member:manage",
            "vm:read",
            "vm:create",
            "vm:update",
            "vm:delete",
            "vm:power",
            "job:read",
            "job:cancel",
            "node:read",
            "network:read",
            "network:manage",
            "volume:read",
            "volume:manage",
            "quota:read",
            "quota:manage",
            "audit:read",
            "reconcile:read",
            "reconcile:run",
            "apikey:manage",
        ],
    },
    ORG_ADMIN: {
        "name": "Organization Administrator",
        "description": "Day-to-day administration of infrastructure and members.",
        "rank": 30,
        "permissions": [
            "org:read",
            "member:read",
            "member:manage",
            "vm:read",
            "vm:create",
            "vm:update",
            "vm:delete",
            "vm:power",
            "job:read",
            "job:cancel",
            "node:read",
            "network:read",
            "network:manage",
            "volume:read",
            "volume:manage",
            "quota:read",
            "audit:read",
            "reconcile:read",
            "apikey:manage",
        ],
    },
    INFRA_OPERATOR: {
        "name": "Infrastructure Operator",
        "description": "Operates virtual machines and storage; cannot manage membership.",
        "rank": 20,
        "permissions": [
            "org:read",
            "member:read",
            "vm:read",
            "vm:create",
            "vm:update",
            "vm:delete",
            "vm:power",
            "job:read",
            "job:cancel",
            "node:read",
            "network:read",
            "volume:read",
            "volume:manage",
            "quota:read",
            "audit:read",
            "reconcile:read",
            "apikey:manage",
        ],
    },
    VIEWER: {
        "name": "Read-Only Viewer",
        "description": "Read-only access to infrastructure and audit data.",
        "rank": 10,
        "permissions": [
            "org:read",
            "member:read",
            "vm:read",
            "job:read",
            "node:read",
            "network:read",
            "volume:read",
            "quota:read",
            "audit:read",
            "reconcile:read",
        ],
    },
}

ROLE_BY_KEY = {key: definition["name"] for key, definition in ROLE_DEFINITIONS.items()}

ALL_PERMISSIONS: dict[str, str] = {
    "org:read": "Read organization details",
    "org:manage": "Update organization settings",
    "member:read": "List organization members",
    "member:manage": "Invite, change roles and remove members",
    "vm:read": "Read virtual machines",
    "vm:create": "Create virtual machines",
    "vm:update": "Update virtual machine configuration",
    "vm:delete": "Delete virtual machines",
    "vm:power": "Start, stop and restart virtual machines",
    "job:read": "Read provisioning jobs",
    "job:cancel": "Cancel provisioning jobs",
    "node:read": "Read compute node inventory",
    "node:manage": "Register and update compute nodes",
    "network:read": "Read networks and IP allocations",
    "network:manage": "Create networks, subnets and allocate IPs",
    "volume:read": "Read volumes and snapshots",
    "volume:manage": "Create, attach, detach and snapshot volumes",
    "quota:read": "Read quota usage",
    "quota:manage": "Modify organization quotas",
    "audit:read": "Read audit events",
    "reconcile:read": "Read reconciliation runs",
    "reconcile:run": "Trigger reconciliation",
    "apikey:manage": "Create and revoke API keys",
}

# Permissions that may never be granted to a tenant-scoped role.
PLATFORM_ONLY = {"*"}
