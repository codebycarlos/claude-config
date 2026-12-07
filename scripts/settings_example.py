"""The public view of a settings.json: what settings.example.json may carry."""

PUBLIC_MARKETPLACES = ("claude-setup-public", "claude-setup-private")
PUBLIC_PLUGIN_SOURCES = ("claude-setup-public", "claude-plugins-official", "builtin")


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


APP_HOOK_MARKERS = ("/Library/Application Support/", "claude-island", ".kanban-code", ".nodeterm", "record-session-tty")


def app_installed(group):
    """A hook that belongs to a desktop app on the author's machine, which the setup does not own."""
    return all(any(marker in h.get("command", "") for marker in APP_HOOK_MARKERS) for h in group.get("hooks") or [{}])
