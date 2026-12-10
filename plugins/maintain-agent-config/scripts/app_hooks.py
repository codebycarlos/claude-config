"""Hook entries that desktop apps install into settings.json and own.

An app rewrites its own entries on every launch, so the setup never compares,
tracks or deletes them. A command belongs to an app when it contains one of the
markers. The nodeterm marker is built in. Any other app's marker sits in
`app-hook-markers.json` at the root of the private half, as {"markers": [...]},
so this public code reads markers generically and names no product. The same file lists
"app_plugin_keys", the `enabledPlugins` keys an app switches on itself: they are ignored
when comparing settings.json and carried over from the live file on a write.
Set APP_HOOK_MARKERS_FILE to read a different file (the tests do).
"""

import json
import os
from pathlib import Path

BUILT_IN = ("/.nodeterm/agent-hooks/",)


def markers_file():
    override = os.environ.get("APP_HOOK_MARKERS_FILE")
    if override:
        return Path(override)
    return Path(__file__).resolve().parents[3].parent / "claude-config-private" / "app-hook-markers.json"


def markers():
    try:
        extra = json.loads(markers_file().read_text(encoding="utf-8")).get("markers") or []
    except (OSError, ValueError, AttributeError):
        extra = []
    return BUILT_IN + tuple(m for m in extra if isinstance(m, str) and m)


def plugin_keys():
    try:
        keys = json.loads(markers_file().read_text(encoding="utf-8")).get("app_plugin_keys") or []
    except (OSError, ValueError, AttributeError):
        keys = []
    return tuple(k for k in keys if isinstance(k, str) and k)


def without_app_plugins(settings, keys=None):
    """The enabledPlugins table with app-owned keys removed."""
    keys = plugin_keys() if keys is None else keys
    return {k: v for k, v in (settings.get("enabledPlugins") or {}).items() if k not in keys}


def owned(hook, found=None):
    command = hook.get("command", "") or ""
    return any(m in command for m in (found or markers()))


def without_app_hooks(settings, found=None):
    """The hooks table with app-owned entries removed, and any group or event left empty.
    A group with no `hooks` key is kept as it is."""
    found = found or markers()
    kept = {}
    for event, groups in (settings.get("hooks") or {}).items():
        out = []
        for group in groups:
            if "hooks" not in group:
                out.append(group)
                continue
            rest = [h for h in group["hooks"] if not owned(h, found)]
            if rest:
                out.append({**group, "hooks": rest})
        if out:
            kept[event] = out
    return kept


def with_live_app_hooks(repo_raw, live_raw, found=None):
    """The repo's settings.json bytes plus every app-owned hook entry from the live file,
    merged per event and never deleted."""
    found = found or markers()
    try:
        repo, live = json.loads(repo_raw), json.loads(live_raw)
    except (TypeError, ValueError):
        return repo_raw
    plugins = repo.get("enabledPlugins")
    for key in plugin_keys():
        if key in (live.get("enabledPlugins") or {}):
            plugins = repo.setdefault("enabledPlugins", {})
            plugins[key] = live["enabledPlugins"][key]
    hooks = repo.setdefault("hooks", {})
    for event, groups in (live.get("hooks") or {}).items():
        for group in groups:
            mine = [h for h in group.get("hooks", []) if owned(h, found)]
            if not mine:
                continue
            target = next((g for g in hooks.setdefault(event, []) if g.get("matcher") == group.get("matcher")), None)
            if target is None:
                target = {**{k: v for k, v in group.items() if k != "hooks"}, "hooks": []}
                hooks[event].append(target)
            have = {h.get("command") for h in target["hooks"]}
            target["hooks"] += [h for h in mine if h.get("command") not in have]
    return (json.dumps(repo, indent=2, ensure_ascii=False) + "\n").encode()
