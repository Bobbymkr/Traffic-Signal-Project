"""Bounded operator authority to let the box write signal timing.

A lease is single-junction, time-windowed, write-budgeted, and only activatable
after a shadow run returned DEPLOY_CANDIDATE. Revocation is immediate: every
subsequent frame is held and the controller is put back on its approved plan.
Stdlib only; no adapter imports.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional


@dataclass
class AuthorityLease:
    intersection_id: str
    operator: str
    shadow_verdict: str
    shadow_report: str = ""
    shadow_sha256: str = ""  # optional integrity pin for the shadow report
    shadow_bundle: str = ""  # optional cosign signature bundle for the report
    expected_identity: str = ""
    expected_oidc_issuer: str = "https://token.actions.githubusercontent.com"
    valid_hours: tuple[int, int] = (0, 24)  # [start, end), local clock
    max_writes: int = 0  # 0 = no writes until explicitly budgeted
    expires_at: Optional[str] = None  # ISO datetime, optional hard stop
    active: bool = True
    writes_used: int = 0


@dataclass
class AuthorityRegistry:
    """One lease per intersection + append-only audit trail."""

    leases: dict[str, AuthorityLease] = field(default_factory=dict)
    audit: list[dict[str, Any]] = field(default_factory=list)

    def activate(self, lease: AuthorityLease, now: Optional[datetime] = None) -> str:
        """Return 'ok' or the reason the lease was refused."""
        if not lease.active:
            return "lease_inactive"
        if lease.shadow_verdict != "DEPLOY_CANDIDATE":
            return "shadow_not_deploy_candidate"
        start, end = lease.valid_hours
        if not (0 <= start < end <= 24):
            return "bad_hours"
        if lease.max_writes <= 0:
            return "no_write_budget"
        expires = self._expiry(lease, now)
        if expires is not None and self._expired(expires, now):
            return "lease_expired"
        self.leases[lease.intersection_id] = lease
        self.audit.append(
            {
                "event": "activate",
                "intersection_id": lease.intersection_id,
                "operator": lease.operator,
                "shadow_report": lease.shadow_report,
                "at": (now or datetime.now()).isoformat(),
            }
        )
        return "ok"

    def authorize(self, intersection_id: str, now: Optional[datetime] = None) -> tuple[bool, str]:
        lease = self.leases.get(intersection_id)
        if lease is None:
            return False, "no_lease"
        now = now or datetime.now()
        if not lease.active:
            return False, "lease_revoked"
        start, end = lease.valid_hours
        if not (start <= now.hour < end):
            return False, "outside_approved_hours"
        expires = self._expiry(lease, now)
        if expires is not None and self._expired(expires, now):
            self.revoke(intersection_id, "lease_expired", now)
            return False, "lease_expired"
        if lease.writes_used >= lease.max_writes:
            self.revoke(intersection_id, "write_budget_exhausted", now)
            return False, "write_budget_exhausted"
        return True, "leased"

    def record_write(self, intersection_id: str, now: Optional[datetime] = None) -> None:
        lease = self.leases.get(intersection_id)
        if lease is not None:
            lease.writes_used += 1
            self.audit.append(
                {
                    "event": "write",
                    "intersection_id": intersection_id,
                    "at": (now or datetime.now()).isoformat(),
                }
            )

    def revoke(self, intersection_id: str, reason: str, now: Optional[datetime] = None) -> bool:
        lease = self.leases.get(intersection_id)
        if lease is None or not lease.active:
            return False
        lease.active = False
        self.audit.append(
            {
                "event": "revoke",
                "intersection_id": intersection_id,
                "reason": reason,
                "at": (now or datetime.now()).isoformat(),
            }
        )
        return True

    @staticmethod
    def _expired(expires: datetime, now: Optional[datetime] = None) -> bool:
        """Timezone-safe expiry comparison (naive expiry is treated as UTC)."""
        current = now or datetime.now(timezone.utc)
        if expires.tzinfo is None and current.tzinfo is None:
            return current >= expires
        if expires.tzinfo is None:
            expires = expires.replace(tzinfo=timezone.utc)
        if current.tzinfo is None:
            current = current.replace(tzinfo=timezone.utc)
        return current >= expires.astimezone(timezone.utc)

    @staticmethod
    def _expiry(lease: AuthorityLease, now: Optional[datetime] = None) -> Optional[datetime]:
        if not lease.expires_at:
            return None
        try:
            return datetime.fromisoformat(lease.expires_at)
        except ValueError:
            return (now or datetime.now()).replace(microsecond=0)  # malformed => expired


def verify_cosign_bundle(
    artifact: Path, bundle: Path, identity: str, issuer: str
) -> tuple[bool, str]:
    """Verify a keyless cosign signature; fail closed if cosign is absent."""
    if not identity:
        return False, "missing_expected_identity"
    exe = shutil.which("cosign")
    if exe is None:
        return False, "cosign_unavailable"
    cmd = [
        exe,
        "verify-blob",
        "--bundle",
        str(bundle),
        "--certificate-identity",
        identity,
        "--certificate-oidc-issuer",
        issuer,
        str(artifact),
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError) as exc:
        return False, f"cosign_error:{exc}"
    if result.returncode != 0:
        return False, "signature_invalid"
    return True, ""


def lease_identity_trusted(
    lease: AuthorityLease, trusted_identities: list[str], pinned_issuer: str
) -> tuple[bool, str]:
    """Production trust check: identity/issuer are pinned by deployment config.

    The lease file alone must never choose its own trust root.
    """
    if not trusted_identities:
        return False, "no_trusted_cosign_identities_configured"
    if lease.expected_identity not in trusted_identities:
        return False, "cosign_identity_not_trusted"
    if lease.expected_oidc_issuer != pinned_issuer:
        return False, "cosign_issuer_not_pinned"
    return True, ""


def load_lease(path: str | Path) -> tuple[Optional[AuthorityLease], str]:
    """Read one lease JSON and return (lease, error). Does not activate it."""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        lease = AuthorityLease(
            intersection_id=str(raw["intersection_id"]),
            operator=str(raw["operator"]),
            shadow_verdict=str(raw.get("shadow_verdict", "")),
            shadow_report=str(raw.get("shadow_report", "")),
            shadow_sha256=str(raw.get("shadow_sha256", "")),
            shadow_bundle=str(raw.get("shadow_bundle", "")),
            expected_identity=str(raw.get("expected_identity", "")),
            expected_oidc_issuer=str(
                raw.get("expected_oidc_issuer", "https://token.actions.githubusercontent.com")
            ),
            valid_hours=tuple(raw.get("valid_hours", [0, 24])),
            max_writes=int(raw.get("max_writes", 0)),
            expires_at=raw.get("expires_at"),
            active=bool(raw.get("active", True)),
        )
        return lease, ""
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return None, f"invalid_lease:{exc}"
