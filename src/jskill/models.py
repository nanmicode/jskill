"""Data models for skills, registry, deploy manifest, and collections."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


class SkillStatus(str, Enum):
    """Enablement state recorded in registry.json (not filesystem deletion)."""

    ENABLED = "enabled"
    DISABLED = "disabled"
    UNKNOWN = "unknown"


class CheckState(str, Enum):
    """Remote/local update check result (check is read-only).

    TRACKED is a registry baseline flag (set by add/track), not a check result.
    Check returns one of the states below.
    """

    UP_TO_DATE = "UP_TO_DATE"
    UPDATE_AVAILABLE = "UPDATE_AVAILABLE"
    LOCAL_CHANGED = "LOCAL_CHANGED"
    UNTRACKED = "UNTRACKED"  # has git source, but no installed commit baseline
    LOCAL_ONLY = "LOCAL_ONLY"  # no reliable remote source
    SOURCE_UNAVAILABLE = "SOURCE_UNAVAILABLE"


@dataclass
class SkillFrontmatter:
    """Parsed YAML frontmatter from SKILL.md."""

    name: Optional[str] = None
    description: Optional[str] = None
    version: Optional[str] = None
    category: Optional[str] = None
    raw: Dict[str, Any] = field(default_factory=dict)
    parse_error: Optional[str] = None
    missing: bool = False


@dataclass
class SkillRecord:
    """One skill entry for list/info/registry."""

    name: str
    path: str
    source: str = "local"
    repository: Optional[str] = None
    source_type: str = "local"
    commit: Optional[str] = None
    branch: Optional[str] = None
    version: Optional[str] = None
    category: Optional[str] = None
    status: str = SkillStatus.ENABLED.value
    description: Optional[str] = None
    frontmatter_name: Optional[str] = None
    has_skill_md: bool = True
    is_symlink: bool = False
    symlink_target: Optional[str] = None
    checksum: Optional[str] = None
    # Checksum recorded when installed/updated from source (detect LOCAL_CHANGED).
    source_checksum: Optional[str] = None
    file_count: int = 0
    size_bytes: int = 0
    mtime: Optional[float] = None
    installed_at: Optional[str] = None
    updated_at: Optional[str] = None
    # True when a git commit baseline exists (set by add from git, or track).
    tracked: bool = False
    installed_targets: List[str] = field(default_factory=list)
    last_audit: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_registry_dict(self) -> Dict[str, Any]:
        """Serialize fields that belong in registry.json."""
        return {
            "name": self.name,
            "path": self.path,
            "source": self.source,
            "repository": self.repository,
            "source_type": self.source_type,
            "commit": self.commit,
            "branch": self.branch,
            "version": self.version,
            "category": self.category,
            "description": self.description,
            "frontmatter_name": self.frontmatter_name,
            "status": self.status,
            "enabled": self.status == SkillStatus.ENABLED.value,
            "tracked": bool(self.tracked),
            "checksum": self.checksum,
            "source_checksum": self.source_checksum,
            "file_count": self.file_count,
            "size_bytes": self.size_bytes,
            "installed_at": self.installed_at,
            "updated_at": self.updated_at,
            "installed_targets": list(self.installed_targets),
            "last_audit": self.last_audit,
            "metadata": dict(self.metadata),
        }


@dataclass
class AuditFinding:
    """Single audit finding with severity."""

    severity: str  # CRITICAL | WARNING | INFO
    code: str
    message: str
    skill: Optional[str] = None
    path: Optional[str] = None
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RegistryDB:
    """On-disk registry database (~/.ai/jskill/registry.json)."""

    version: int = 2
    skill_root: str = ""
    skills: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    updated_at: Optional[str] = None
    last_backup: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": self.version,
            "skill_root": self.skill_root,
            "updated_at": self.updated_at,
            "last_backup": self.last_backup,
            "skills": self.skills,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "RegistryDB":
        return cls(
            version=int(data.get("version", 1)),
            skill_root=str(data.get("skill_root", "")),
            skills=dict(data.get("skills") or {}),
            updated_at=data.get("updated_at"),
            last_backup=data.get("last_backup"),
        )


@dataclass
class DeployManifest:
    """Tracks which skills are installed on which agent targets."""

    version: int = 1
    # target -> skill -> {checksum, source_checksum, installed_at, path}
    targets: Dict[str, Dict[str, Dict[str, Any]]] = field(default_factory=dict)
    updated_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": self.version,
            "updated_at": self.updated_at,
            "targets": self.targets,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "DeployManifest":
        return cls(
            version=int(data.get("version", 1)),
            targets=dict(data.get("targets") or {}),
            updated_at=data.get("updated_at"),
        )


@dataclass
class CollectionsDB:
    """Named lists of skill names (no skill content copies)."""

    version: int = 1
    collections: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    updated_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "version": self.version,
            "updated_at": self.updated_at,
            "collections": self.collections,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CollectionsDB":
        return cls(
            version=int(data.get("version", 1)),
            collections=dict(data.get("collections") or {}),
            updated_at=data.get("updated_at"),
        )
