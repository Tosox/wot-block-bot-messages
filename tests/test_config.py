"""Run with: py -2 tests/test_config.py (ModsSettingsAPI is faked)"""
import json
import os
import shutil
import sys
import tempfile
import time
import types

sys.dont_write_bytecode = True  # keep src/ clean, build.py compiles its own copy
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))


class Event(object):
    def __init__(self):
        self.handlers = []

    def __iadd__(self, fn):
        self.handlers.append(fn)
        return self

    def __isub__(self, fn):
        self.handlers.remove(fn)
        return self

    def __call__(self, *args):
        for fn in self.handlers:
            fn(*args)


class FakeApi(object):
    """Mirrors the parts of modsSettingsApi/api.py the mod uses, incl. version-based template compare."""

    def __init__(self, stored_template=None, stored_settings=None):
        self.state = {'templates': {}, 'settings': {}}
        if stored_template:
            self.state['templates']['de.tosox.block_bot_messages'] = stored_template
            self.state['settings']['de.tosox.block_bot_messages'] = stored_settings
        self.onSettingsChanged = Event()
        self.onWindowOpened = Event()

    def _same(self, template, linkage):
        stored = self.state['templates'].get(linkage)
        return stored and not template['settingsVersion'] > stored['settingsVersion']

    def getModSettings(self, linkage, template):
        return self.state['settings'][linkage] if self._same(template, linkage) else None

    def setModTemplate(self, linkage, template, callback, buttonHandler=None):
        self.state['templates'][linkage] = template
        # Like api.getSettingsFromTemplate: the new settings are the values written in the template
        values = dict((c['varName'], c['value']) for c in template['column1'] if 'varName' in c)
        values['enabled'] = template['enabled']
        self.state['settings'][linkage] = values
        self.onSettingsChanged += callback
        return self.state['settings'][linkage]

    def registerCallback(self, linkage, callback, buttonHandler=None):
        self.onSettingsChanged += callback


def label(text, tooltip=None):
    return {'type': 'Label', 'text': text, 'tooltip': tooltip}


def checkbox(text, varName, value, tooltip=None):
    return {'type': 'CheckBox', 'text': text, 'varName': varName, 'value': value}


api_module = types.ModuleType('gui.modsSettingsApi')
api_module.templates = types.ModuleType('templates')
api_module.templates.createLabel = label
api_module.templates.createCheckbox = checkbox
api_module.templates.createEmpty = lambda: {'type': 'Empty'}
sys.modules['gui'] = types.ModuleType('gui')
sys.modules['gui.modsSettingsApi'] = api_module
client_language = ['en']
sys.modules['helpers'] = types.ModuleType('helpers')
sys.modules['helpers'].getClientLanguage = lambda: client_language[0]

from block_bot_messages import config  # noqa: E402

config.log = lambda msg: None
tmp = tempfile.mkdtemp()
config._BLOCKED_PATH = os.path.join(tmp, 'block_bot_messages', 'blocked.json')


def saved():
    with open(config._BLOCKED_PATH) as f:
        return json.load(f)
LINKAGE = config.LINKAGE
DAY = 24 * 60 * 60


def fresh(api):
    """Simulate a new game start with the given API."""
    config.fini()
    del config._blocked[:]
    config.settings.update({'enabled': True, 'debugNotifications': False})
    api_module.g_modsSettingsApi = api
    config.init()


# First launch: registers the template with the defaults
api = FakeApi()
fresh(api)
assert config.settings == {'enabled': True, 'debugNotifications': False}
assert api.state['templates'][LINKAGE]['column1'][-1]['text'] == 'Bot messages blocked in the last 30 days: 0'
assert 'No bot messages blocked yet.' in api.state['templates'][LINKAGE]['column1'][-1]['tooltip']

# An older template version is replaced with the current layout,
# and the user's values carry over while a removed setting is dropped
api = FakeApi(stored_template={'settingsVersion': 0, 'enabled': False, 'column1': [label('stale'), checkbox('x', 'debugNotifications', True)]},
              stored_settings={'enabled': False, 'debugNotifications': True, 'removedSetting': 3})
fresh(api)
assert config.settings == {'enabled': False, 'debugNotifications': True}
assert api.state['settings'][LINKAGE] == {'enabled': False, 'debugNotifications': True}
assert api.state['templates'][LINKAGE]['column1'][-1]['text'].startswith('Bot messages blocked')

# Later launch: saved settings are kept although the label text in the stored template differs
old, recent = time.time() - 31 * DAY, time.time() - DAY
os.makedirs(os.path.dirname(config._BLOCKED_PATH))
with open(config._BLOCKED_PATH, 'w') as f:
    json.dump([[old, 'expiredBot'], [recent, 'recentBot']], f)
api = FakeApi(stored_template={'settingsVersion': 1, 'enabled': False, 'column1': [checkbox('x', 'debugNotifications', True), {'type': 'Empty'}, label('stale')]},
              stored_settings={'enabled': False, 'debugNotifications': True})
fresh(api)
assert config.settings == {'enabled': False, 'debugNotifications': True}

# The stale stored label is refreshed at startup and after each block without onWindowOpened,
# because Aslain's Mod Menu never fires it
assert api.state['templates'][LINKAGE]['column1'][-1]['text'] == 'Bot messages blocked in the last 30 days: 1'
# Refreshing re-registers through setModTemplate without stacking callbacks or changing settings
config._refresh_template()
config._refresh_template()
assert api.onSettingsChanged.handlers == [config._on_settings_changed]
assert config.settings == {'enabled': False, 'debugNotifications': True}

# Entries older than 30 days are dropped
assert config._blocked == [[recent, 'recentBot']]
config.record_blocked('newBot')
assert [name for _, name in saved()] == ['recentBot', 'newBot']
stats = api.state['templates'][LINKAGE]['column1'][-1]
assert stats['text'] == 'Bot messages blocked in the last 30 days: 2'
assert stats['tooltip'].index('newBot') < stats['tooltip'].index('recentBot') and 'expiredBot' not in stats['tooltip']

# The tooltip lists the newest names first, capped
for i in range(config._TOOLTIP_NAMES + 5):
    config.record_blocked('bot%d' % i)
api.onWindowOpened()
tooltip = api.state['templates'][LINKAGE]['column1'][-1]['tooltip']
body = tooltip.split('{BODY}')[1].split('{/BODY}')[0].split('\n')
assert len(body) == config._TOOLTIP_NAMES
assert body[0].endswith('bot%d' % (config._TOOLTIP_NAMES + 4)) and 'newBot' not in tooltip

# Changes from the window apply right away, other mods' changes are ignored
api.onSettingsChanged('some.other.mod', {'enabled': True})
assert config.settings['enabled'] is False
api.onSettingsChanged(LINKAGE, {'enabled': True, 'debugNotifications': False})
assert config.settings == {'enabled': True, 'debugNotifications': False}

# Unloading unsubscribes
config.fini()
assert not api.onSettingsChanged.handlers and not api.onWindowOpened.handlers

# API present but broken (None): defaults, and the count is still saved and loaded
fresh(None)
assert config.settings == {'enabled': True, 'debugNotifications': False}
config.record_blocked('offline')
count = len(saved())
fresh(None)
assert len(config._blocked) == count and config._blocked[-1][1] == 'offline'

# A broken file must not stop the settings registration
with open(config._BLOCKED_PATH, 'w') as f:
    f.write('not json')
api = FakeApi()
fresh(api)
assert config._blocked == [] and LINKAGE in api.state['templates'] and api.onWindowOpened.handlers

# Every language has the same keys and placeholders as English
import re  # noqa: E402
from block_bot_messages import translations  # noqa: E402

for lang, labels in translations.LABELS.items():
    assert set(labels) == set(translations.LABELS['en']), lang
    for key, text in labels.items():
        assert set(re.findall(r'{\w+}', text)) == set(re.findall(r'{\w+}', translations.LABELS['en'][key])), (lang, key)

# Unknown language or missing key falls back to English
client_language[0] = 'xx'
assert translations.label('notify_from', name='a') == u'From: a'
client_language[0] = 'de'
del translations.LABELS['de']['notify_title']
assert translations.label('notify_title') == u'Bot message blocked'

# A language change shows up the next time the window opens
api = FakeApi()
fresh(api)
api.onWindowOpened()
assert api.state['templates'][LINKAGE]['modDisplayName'] == u'Bot-Nachrichten blockieren'
assert api.state['templates'][LINKAGE]['column1'][-1]['text'] == u'In den letzten 30 Tagen blockierte Bot-Nachrichten: 0'
shutil.rmtree(tmp)
print('ok')
