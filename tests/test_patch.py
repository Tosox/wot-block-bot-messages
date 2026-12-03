"""Run with: py -2 tests/test_patch.py (game modules are stubbed)"""
import os
import sys
import types

sys.dont_write_bytecode = True  # keep src/ clean, build.py compiles its own copy
sys.path.insert(0,os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'src'))


def stub(name, **attrs):
    module = types.ModuleType(name)
    module.__dict__.update(attrs)
    sys.modules[name] = module


class Obj(object):
    def __init__(self, **attrs):
        self.__dict__.update(attrs)


callbacks = []  # (delay, fn)
requests = []   # (db_id, callback)
notifications = []
delivered = []


class Player(object):
    def requestPlayerInfo(self, db_id, callback):
        requests.append((db_id, callback))


big_world = Obj(callback=lambda delay, fn: callbacks.append((delay, fn)) or len(callbacks),
                cancelCallback=lambda timer: None, player=Player)
events = Obj(isPlayerEntityChanging=False)


class Provider(object):
    usersStorage = Obj(getUser=lambda db_id: Obj(getTags=lambda: {'friend'}) if db_id == 2 else None)

    def addMessage(self, jid, message):
        delivered.append(message.body)

    def _searchChannel(self, jid):
        return None, ('chat' if jid.getDatabaseID() == 3 else None)


class Dossier(object):
    def __init__(self, descr, db_id):
        self.descr = descr

    def getTotalStats(self):
        return Obj(getBattlesCount=lambda: self.descr)


sys.modules['BigWorld'] = big_world
stub('PlayerEvents', g_playerEvents=events)
stub('dossiers2', getAccountDossierDescr=int)
stub('messenger')
stub('messenger.m_constants', USER_TAG=Obj(filterClosedContactsTags=lambda tags: tags))
stub('messenger.proto')
stub('messenger.proto.xmpp')
stub('messenger.proto.xmpp.messages')
stub('messenger.proto.xmpp.messages.chat_session', ChatSessionsProvider=Provider)
stub('helpers', getClientLanguage=lambda: 'en')
stub('gui', SystemMessages=Obj(pushMessage=lambda text, type: notifications.append(text),
                               SM_TYPE=Obj(Warning='warning')))
sys.modules['gui.SystemMessages'] = sys.modules['gui'].SystemMessages
stub('gui.shared')
stub('gui.shared.formatters', text_styles=Obj(main=lambda s: s, middleTitle=lambda s: s))
stub('gui.shared.gui_items')
stub('gui.shared.gui_items.dossier', AccountDossier=Dossier)

from block_bot_messages import patch  # noqa: E402

patch.log = lambda msg: None


def send(db_id, body='hi', history=False):
    jid = Obj(getDatabaseID=lambda: db_id, getNode=lambda: str(db_id))
    Provider().addMessage(jid, Obj(isHistory=lambda: history, body=body, accountDBID=db_id, accountName='n%d' % db_id))


def tick():
    """Run the next lookup-queue tick (callbacks with delay below the timeout)."""
    for i, (delay, fn) in enumerate(callbacks):
        if delay < patch._RESPONSE_TIMEOUT:
            del callbacks[i]
            return fn()
    raise AssertionError('no queue tick scheduled')


def answer(db_id, battles=None, code=0):
    for i, (rid, callback) in enumerate(requests):
        if rid == db_id:
            del requests[i]
            return callback(code, db_id, '' if battles is None else str(battles))
    raise AssertionError('no request for %d' % db_id)


from block_bot_messages import config  # noqa: E402

config.log = patch.log
import tempfile  # noqa: E402
config._BLOCKED_PATH = os.path.join(tempfile.mkdtemp(), 'blocked.json')
config.init()  # gui.modsSettingsApi is not stubbed: the API is optional
assert config.settings == {'enabled': True, 'debugNotifications': False}
config.settings['debugNotifications'] = True

patch.apply_patch()
patch.apply_patch()  # idempotent

# Friend, open chat, history and empty messages are delivered straight away
send(2, 'friend')
send(3, 'open chat')
send(4, 'old', history=True)
send(5, '')
assert delivered == ['friend', 'open chat', 'old', '']
assert not callbacks

# A stranger's messages are held until the lookup answers, with one lookup per sender
send(6, 'bot 1')
send(6, 'bot 2')
send(7, 'human')
assert delivered[4:] == []
tick()
tick()
assert [r[0] for r in requests] == [6, 7]

# 0 battles: dropped with a notification per message; otherwise delivered in order
answer(6, battles=0)
answer(7, battles=12)
assert delivered[4:] == ['human']
assert len(notifications) == 2 and 'bot 1' in notifications[0] and 'n6' in notifications[0]

# The verdict is cached: no new lookup for later messages
send(6, 'bot 3')
send(7, 'human 2')
assert delivered[-1] == 'human 2' and 'bot 3' in notifications[-1] and not requests
assert len(config._blocked) == 3

# Notifications off: still blocked and counted, just silent
config.settings['debugNotifications'] = False
send(6, 'bot 4')
assert len(notifications) == 3 and len(config._blocked) == 4 and delivered[-1] == 'human 2'
config.settings['debugNotifications'] = True

# Master switch off: everything is delivered, even known bots, with no lookup
config.settings['enabled'] = False
send(6, 'bot while off')
send(11, 'stranger while off')
assert delivered[-2:] == ['bot while off', 'stranger while off'] and 11 not in patch._pending
config.settings['enabled'] = True

# A server error delivers the message and does not cache, so the next one asks again
send(8, 'hidden profile')
tick()
answer(8, code=-6)
assert delivered[-1] == 'hidden profile'
send(8, 'again')
assert 8 in patch._pending

# No answer at all: the timeout delivers the held messages
callbacks[:] = [c for c in callbacks if c[0] < patch._RESPONSE_TIMEOUT]
tick()
timeouts = [fn for delay, fn in callbacks if delay == patch._RESPONSE_TIMEOUT]
assert len(timeouts) == 1
timeouts[0]()
assert delivered[-1] == 'again' and 8 not in patch._pending
answer(8, battles=0)  # a late answer must not deliver twice
assert delivered.count('again') == 1

# Waits outside the hangar instead of losing the lookup, also while the entity changes
while any(delay < patch._RESPONSE_TIMEOUT for delay, _ in callbacks):
    tick()  # drain until the queue goes idle
del callbacks[:]
del requests[:]
big_world.player = lambda: None
send(9, 'in battle')
tick()
assert not requests and len(callbacks) == 1
big_world.player = Player
events.isPlayerEntityChanging = True
tick()
assert not requests
events.isPlayerEntityChanging = False
tick()
assert [r[0] for r in requests] == [9]

# A broken check must never lose the message
Provider.usersStorage = None
send(10, 'broken')
assert delivered[-1] == 'broken'

# Unloading delivers what is still held, then restores vanilla
patch.remove_patch()
assert delivered[-1] == 'in battle'
patch.remove_patch()
send(6, 'after unload')
assert delivered[-1] == 'after unload' and not patch._pending and not patch._verdicts
print('ok')
