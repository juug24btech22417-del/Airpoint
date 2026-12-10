"""Application-aware gesture profiles.

Profiles override gesture bindings and enable flags per foreground application.
Defaults use only shortcuts the target application actually documents; nothing is
claimed to work universally (see docs/gestures.md).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from airpoint.gestures.defs import ACTION_LIBRARY, GESTURES, ActionSpec

log = logging.getLogger(__name__)


def _lib(*names: str) -> dict[str, ActionSpec]:
    return {name: ACTION_LIBRARY[name] for name in names}


DEFAULT_PROFILES: dict[str, dict] = {
    "default": {
        "label": "Default",
        "apps": [],
        "bindings": {},
        "disabled": [],
    },
    "desktop": {
        "label": "Windows Desktop / Explorer",
        "apps": ["explorer.exe", "progman.exe"],
        "bindings": {
            "secondary_swipe_left": _lib("browser_back")["browser_back"],
            "secondary_swipe_right": _lib("browser_forward")["browser_forward"],
        },
        "disabled": [],
    },
    "chrome": {
        "label": "Chrome / Browsers",
        "apps": ["chrome.exe"],
        "bindings": {
            "secondary_swipe_left": ACTION_LIBRARY["browser_back"],
            "secondary_swipe_right": ACTION_LIBRARY["browser_forward"],
            "secondary_swipe_up": ACTION_LIBRARY["next_track"],
            "dual_zoom": ACTION_LIBRARY["none"],  # zoom handled as Ctrl+wheel by engine
        },
        "disabled": [],
    },
    "edge": {
        "label": "Microsoft Edge",
        "apps": ["msedge.exe"],
        "bindings": {
            "secondary_swipe_left": ACTION_LIBRARY["browser_back"],
            "secondary_swipe_right": ACTION_LIBRARY["browser_forward"],
        },
        "disabled": [],
    },
    "vscode": {
        "label": "Visual Studio Code",
        "apps": ["code.exe"],
        "bindings": {
            "secondary_swipe_left": ACTION_LIBRARY["undo"],
            "secondary_swipe_right": ACTION_LIBRARY["redo"],
            "secondary_pinch": ACTION_LIBRARY["copy"],
        },
        "disabled": ["dual_rotate"],
    },
    "powerpoint": {
        "label": "PowerPoint",
        "apps": ["powerpnt.exe"],
        "bindings": {
            # In presentation mode PageUp/PageDown change slides.
            "secondary_swipe_left": ActionSpec(kind="key", keys=("pageup",)),
            "secondary_swipe_right": ActionSpec(kind="key", keys=("pagedown",)),
            "secondary_swipe_up": ACTION_LIBRARY["none"],
            "secondary_swipe_down": ACTION_LIBRARY["none"],
        },
        "disabled": ["dual_rotate", "dual_zoom"],
    },
    "pdf": {
        "label": "PDF Readers",
        "apps": ["acrord32.exe", "sumatrapdf.exe", "foxitreader.exe"],
        "bindings": {
            "secondary_swipe_left": ActionSpec(kind="key", keys=("pageup",)),
            "secondary_swipe_right": ActionSpec(kind="key", keys=("pagedown",)),
        },
        "disabled": ["dual_rotate"],
    },
    "media": {
        "label": "Media Players",
        "apps": ["vlc.exe", "wmplayer.exe", "mpc-hc64.exe"],
        "bindings": {
            "secondary_pinch": ACTION_LIBRARY["play_pause"],
            "secondary_swipe_left": ACTION_LIBRARY["prev_track"],
            "secondary_swipe_right": ACTION_LIBRARY["next_track"],
        },
        "disabled": [],
    },
    "spotify": {
        "label": "Spotify",
        "apps": ["spotify.exe"],
        "bindings": {
            "secondary_pinch": ACTION_LIBRARY["play_pause"],
            "secondary_swipe_left": ACTION_LIBRARY["prev_track"],
            "secondary_swipe_right": ACTION_LIBRARY["next_track"],
        },
        "disabled": [],
    },
    "image": {
        "label": "Image Viewers",
        "apps": ["photos.exe", "irfanview.exe", "gimp-2.10.exe"],
        "bindings": {
            "secondary_swipe_left": ActionSpec(kind="key", keys=("ctrl", "minus")),
            "secondary_swipe_right": ActionSpec(kind="key", keys=("ctrl", "=")),
        },
        "disabled": [],
    },
}


@dataclass
class Profile:
    name: str
    label: str
    apps: list[str] = field(default_factory=list)
    bindings: dict[str, ActionSpec] = field(default_factory=dict)
    disabled: list[str] = field(default_factory=list)
    enabled: bool = True

    def to_dict(self) -> dict:
        return {
            "label": self.label,
            "apps": list(self.apps),
            "bindings": {
                k: {
                    "kind": v.kind, "button": v.button, "keys": list(v.keys),
                    "command": v.command, "repeat": v.repeat,
                    "requires_confirm": v.requires_confirm,
                }
                for k, v in self.bindings.items()
            },
            "disabled": list(self.disabled),
            "enabled": self.enabled,
        }

    @classmethod
    def from_dict(cls, name: str, data: dict) -> "Profile":
        bindings = {}
        for gid, raw in (data.get("bindings") or {}).items():
            if gid not in GESTURES:
                continue
            if isinstance(raw, ActionSpec):
                # built-in defaults store real ActionSpec objects
                bindings[gid] = raw
                continue
            bindings[gid] = ActionSpec(
                kind=raw.get("kind", "none"),
                button=raw.get("button", "left"),
                keys=tuple(raw.get("keys", ())),
                command=raw.get("command", ""),
                repeat=int(raw.get("repeat", 1)),
                requires_confirm=bool(raw.get("requires_confirm", False)),
            )
        return cls(
            name=name,
            label=data.get("label", name.title()),
            apps=list(data.get("apps") or []),
            bindings=bindings,
            disabled=[g for g in data.get("disabled") or [] if g in GESTURES],
            enabled=bool(data.get("enabled", True)),
        )


class ProfileManager:
    def __init__(self, store=None) -> None:
        self._profiles: dict[str, Profile] = {}
        self.store = store
        self.active = "default"
        for name, data in DEFAULT_PROFILES.items():
            self._profiles[name] = Profile.from_dict(name, data)
        if store is not None:
            for name in store.list_profiles("app_profiles"):
                data = store.load_profile("app_profiles", name)
                if data:
                    self._profiles[name] = Profile.from_dict(name, data)

    # ------------------------------------------------------------------
    def all(self) -> list[Profile]:
        return sorted(self._profiles.values(), key=lambda p: (p.name != "default", p.label))

    def get(self, name: str) -> Profile | None:
        return self._profiles.get(name)

    def upsert(self, profile: Profile) -> None:
        self._profiles[profile.name] = profile
        if self.store is not None:
            self.store.save_profile("app_profiles", profile.name, profile.to_dict())

    def remove(self, name: str) -> None:
        if name == "default":
            raise ValueError("the default profile cannot be deleted")
        self._profiles.pop(name, None)
        if self.store is not None:
            self.store.delete_profile("app_profiles", name)

    def reset_defaults(self) -> None:
        for name, data in DEFAULT_PROFILES.items():
            self._profiles[name] = Profile.from_dict(name, data)
        if self.store is not None:
            for name in DEFAULT_PROFILES:
                self.store.save_profile("app_profiles", name, self._profiles[name].to_dict())

    def resolve(self, exe: str) -> Profile:
        exe = (exe or "").lower()
        for profile in self._profiles.values():
            if profile.enabled and exe in profile.apps:
                return profile
        return self._profiles["default"]

    def apply(self, profile: Profile) -> tuple[dict[str, ActionSpec], set[str]]:
        """Return (bindings, enabled gesture ids) for the recognizer."""
        bindings = {gid: spec.default_action for gid, spec in GESTURES.items()}
        enabled = {gid for gid, spec in GESTURES.items() if spec.enabled}
        bindings.update(profile.bindings)
        enabled.difference_update(profile.disabled)
        self.active = profile.name
        return bindings, enabled
