"""User profiles: Work / Personal / Creative — each has separate memory, style, and model settings."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

_PROFILES_DIR = Path.home() / ".nexus" / "profiles"

BUILT_IN_PROFILES = ["work", "personal", "creative"]


@dataclass
class Profile:
    id: str
    name: str
    icon: str = "👤"
    system_prompt: str = ""
    model_config: dict = field(default_factory=dict)   # overrides for this profile
    memory_file: str = ""   # relative path under ~/.nexus/memory/

    def display_name(self) -> str:
        return f"{self.icon} {self.name}"


_DEFAULTS: dict[str, Profile] = {
    "work": Profile(
        id="work", name="Work", icon="💼",
        system_prompt="You are a professional assistant. Be concise, accurate, and business-appropriate.",
        memory_file="work.md",
    ),
    "personal": Profile(
        id="personal", name="Personal", icon="🏠",
        system_prompt="",
        memory_file="preferences.md",
    ),
    "creative": Profile(
        id="creative", name="Creative", icon="🎨",
        system_prompt="You are a creative collaborator. Be imaginative, playful, and exploratory.",
        model_config={"temperature": 0.9},
        memory_file="",
    ),
}


class ProfileManager:
    """Load, save, and switch user profiles."""

    def __init__(self, profiles_dir: Path | None = None):
        self._dir = profiles_dir or _PROFILES_DIR
        self._dir.mkdir(parents=True, exist_ok=True)
        self._profiles: dict[str, Profile] = {}
        self._active_id: str = "personal"
        self._load_all()

    # ── Public API ──────────────────────────────────────────────────────────

    def all_profiles(self) -> list[Profile]:
        return list(self._profiles.values())

    def active(self) -> Profile:
        return self._profiles.get(self._active_id, _DEFAULTS["personal"])

    def switch(self, profile_id: str) -> Profile:
        if profile_id not in self._profiles:
            raise KeyError(f"Unknown profile: {profile_id!r}")
        self._active_id = profile_id
        self._save_state()
        return self._profiles[profile_id]

    def create(self, profile_id: str, name: str, icon: str = "👤",
               system_prompt: str = "") -> Profile:
        p = Profile(id=profile_id, name=name, icon=icon, system_prompt=system_prompt)
        self._profiles[profile_id] = p
        self._save_profile(p)
        return p

    def update(self, profile: Profile):
        self._profiles[profile.id] = profile
        self._save_profile(profile)

    def delete(self, profile_id: str) -> bool:
        if profile_id in BUILT_IN_PROFILES:
            return False  # Cannot delete built-ins
        self._profiles.pop(profile_id, None)
        try:
            (self._dir / f"{profile_id}.json").unlink(missing_ok=True)
        except OSError:
            pass
        if self._active_id == profile_id:
            self._active_id = "personal"
            self._save_state()
        return True

    # ── Internals ───────────────────────────────────────────────────────────

    def _load_all(self):
        # Seed with built-ins
        for pid, p in _DEFAULTS.items():
            self._profiles[pid] = p

        # Load saved custom/overridden profiles
        for f in self._dir.glob("*.json"):
            if f.stem == "_state":
                continue
            try:
                data = json.loads(f.read_text(encoding="utf-8"))
                p = Profile(**{k: v for k, v in data.items()
                               if k in Profile.__dataclass_fields__})
                self._profiles[p.id] = p
            except Exception:
                pass

        # Load active profile state
        state_file = self._dir / "_state.json"
        if state_file.exists():
            try:
                state = json.loads(state_file.read_text(encoding="utf-8"))
                self._active_id = state.get("active", "personal")
            except Exception:
                pass

    def _save_profile(self, p: Profile):
        path = self._dir / f"{p.id}.json"
        path.write_text(json.dumps(asdict(p), indent=2), encoding="utf-8")

    def _save_state(self):
        (self._dir / "_state.json").write_text(
            json.dumps({"active": self._active_id}), encoding="utf-8"
        )
