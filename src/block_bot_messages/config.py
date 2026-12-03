import json
import os
import time

from block_bot_messages.log import log
from block_bot_messages.translations import label
from block_bot_messages.util import safe


LINKAGE = 'de.tosox.block_bot_messages'
# Bump when a setting is added or removed, so the API rebuilds the stored settings
_SETTINGS_VERSION = 1
# Own file instead of the API's saveModData: Aslain's ModsSettings bridge drops its binary pickles
_BLOCKED_PATH = 'mods/configs/block_bot_messages/blocked.json'
_COUNT_DAYS = 30
_TOOLTIP_NAMES = 25

settings = {'enabled': True, 'debugNotifications': False}
_blocked = []  # [time, name], oldest first
_api = None


def _recent(entries):
    cutoff = time.time() - _COUNT_DAYS * 24 * 60 * 60
    return [e for e in entries if e[0] >= cutoff]


def _stats_text():
    return label('stats', days=_COUNT_DAYS, count=len(_recent(_blocked)))


def _stats_tooltip():
    latest = _recent(_blocked)[-_TOOLTIP_NAMES:]
    if latest:
        lines = '\n'.join('%s  %s' % (time.strftime('%d.%m. %H:%M', time.localtime(t)), name)
                          for t, name in reversed(latest))
    else:
        lines = label('stats_tooltip_empty')
    return u'{HEADER}%s{/HEADER}{BODY}%s{/BODY}' % (label('stats_tooltip_title'), lines)


def _template():
    from gui.modsSettingsApi import templates
    return {
        'modDisplayName': label('name'),
        # Compare by version, not content, so the changing count does not reset the settings
        'settingsVersion': _SETTINGS_VERSION,
        'enabled': settings['enabled'],
        'column1': [
            templates.createCheckbox(
                label('notify_setting'), 'debugNotifications', settings['debugNotifications'],
                tooltip=u'{HEADER}%s{/HEADER}{BODY}%s{/BODY}' % (label('notify_setting'),
                                                                label('notify_setting_tooltip'))),
            templates.createEmpty(),
            templates.createLabel(_stats_text(), tooltip=_stats_tooltip()),
        ],
    }


@safe
def _on_settings_changed(linkage, new_settings):
    if linkage == LINKAGE:
        settings.update(new_settings)


@safe
def _refresh_template():
    # Keep the count and the client language current in both settings windows
    if _api is not None:
        # Aslain's Mod Menu keeps its own copy, updated only through setModTemplate (it never fires
        # onWindowOpened); setModTemplate subscribes the callback again, so drop it first
        _api.onSettingsChanged -= _on_settings_changed
        _api.setModTemplate(LINKAGE, _template(), _on_settings_changed)
        # izeberg's API keeps a same-version template, so replace its stored copy directly
        _api.state['templates'][LINKAGE] = _template()


@safe
def _load_blocked():
    if os.path.exists(_BLOCKED_PATH):
        with open(_BLOCKED_PATH, 'r') as f:
            _blocked[:] = _recent(json.load(f))


@safe
def _save_blocked():
    folder = os.path.dirname(_BLOCKED_PATH)
    if not os.path.exists(folder):
        os.makedirs(folder)
    with open(_BLOCKED_PATH, 'w') as f:
        json.dump(_blocked, f)


def record_blocked(name):
    _blocked[:] = _recent(_blocked) + [[time.time(), name]]
    _save_blocked()
    _refresh_template()


@safe
def init():
    global _api
    _load_blocked()
    try:
        from gui.modsSettingsApi import g_modsSettingsApi
    except ImportError:
        log('ModsSettingsAPI not installed, using defaults')
        return
    if g_modsSettingsApi is None:
        log('ModsSettingsAPI failed to load, using defaults')
        return

    saved = g_modsSettingsApi.getModSettings(LINKAGE, _template())
    if saved:
        g_modsSettingsApi.registerCallback(LINKAGE, _on_settings_changed)
    else:
        # A newer template makes the API reset to the values in the
        # template, so put the previous values in it
        previous = g_modsSettingsApi.state['settings'].get(LINKAGE) or {}
        settings.update((k, v) for k, v in previous.items() if k in settings)
        saved = g_modsSettingsApi.setModTemplate(LINKAGE, _template(), _on_settings_changed)
    settings.update(saved or {})
    g_modsSettingsApi.onWindowOpened += _refresh_template
    _api = g_modsSettingsApi
    _refresh_template()


@safe
def fini():
    global _api
    if _api is None:
        return
    _api.onSettingsChanged -= _on_settings_changed
    _api.onWindowOpened -= _refresh_template
    _api = None
