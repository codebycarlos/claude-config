"""The public view of a settings.json: what settings.example.json may carry."""

from app_hooks import markers, owned, without_app_hooks, without_app_plugins

PUBLIC_MARKETPLACES = ("claude-config", "claude-config-private")
PUBLIC_PLUGIN_SOURCES = ("claude-config", "claude-plugins-official", "builtin")


def public_example(settings):
    shown = dict(settings)
    markets = shown.get("extraKnownMarketplaces", {})
    shown["extraKnownMarketplaces"] = {k: v for k, v in markets.items() if k in PUBLIC_MARKETPLACES}
    plugins = shown.get("enabledPlugins", {})
    shown["enabledPlugins"] = {k: v for k, v in plugins.items() if k.rsplit("@", 1)[-1] in PUBLIC_PLUGIN_SOURCES}
    if str(shown.get("theme", "")).startswith("custom:"):
        del shown["theme"]
    shown.pop("skipDangerousModePermissionPrompt", None)
    shown["hooks"] = {event: kept for event, groups in (shown.get("hooks") or {}).items() if (kept := [g for g in groups if not app_installed(g)])}
    return shown


APP_HOOK_MARKERS = ("/Library/Application Support/", "claude-island", ".kanban-code", "/.nodeterm/agent-hooks/", "record-session-tty")


def app_installed(group):
    """A hook that belongs to a desktop app on the author's machine, which the setup does not own."""
    return all(any(marker in h.get("command", "") for marker in APP_HOOK_MARKERS) or owned(h) for h in group.get("hooks") or [{}])


def without_nodeterm_hooks(settings):
    """A copy of the settings without the hooks the apps install, and any group left empty.

    The apps rewrite those themselves on every launch, so the private repo does not track them.
    """
    shown = dict(settings)
    shown["hooks"] = without_app_hooks(settings)
    if "enabledPlugins" in settings:
        shown["enabledPlugins"] = without_app_plugins(settings)
    return shown
