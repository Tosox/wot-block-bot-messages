from functools import partial

from block_bot_messages import config
from block_bot_messages.log import log
from block_bot_messages.translations import label
from block_bot_messages.util import safe


# The server allows one dossier request per second
_LOOKUP_INTERVAL = 1.1
_NOT_IN_HANGAR_RETRY = 1.0
_RESPONSE_TIMEOUT = 10.0

_orig_add_message = None
_queue = []
_pending = {}   # db_id -> [(provider, jid, message), ...] held until the lookup finishes
_verdicts = {}  # db_id -> True if blocked, for the rest of the session
_timer = None


@safe
def _notify_blocked(name, message):
    import gui.SystemMessages as SystemMessages
    from gui.shared.formatters import text_styles

    # message.body was already HTML-escaped by the vanilla chat filters
    body = text_styles.main(label('notify_from', name=name)) + '\n' + text_styles.main(message.body)
    SystemMessages.pushMessage(text_styles.middleTitle(label('notify_title')) + '\n' + body,
                               type=SystemMessages.SM_TYPE.Warning)


@safe
def _is_bot(db_id, name, code, dossier):
    log('response id=%d name=%r code=%d dossier_bytes=%d' % (db_id, name, code, len(dossier)))
    if code < 0:
        return None

    import dossiers2
    from gui.shared.gui_items.dossier import AccountDossier

    battles = AccountDossier(dossiers2.getAccountDossierDescr(dossier), db_id).getTotalStats().getBattlesCount()
    log('result id=%d name=%r battles=%d %s' % (db_id, name, battles, 'blocked' if battles == 0 else 'allowed'))
    return battles == 0


def _block(db_id, name, message):
    log('blocked id=%d name=%r' % (db_id, name))
    config.record_blocked(name)
    if config.settings['debugNotifications']:
        _notify_blocked(name, message)


def _release(held):
    for provider, jid, message in held:
        _orig_add_message(provider, jid, message)


def _finish(db_id, name, held, blocked):
    if blocked:
        for _, _, message in held:
            _block(db_id, name, message)
        return
    _release(held)


def _on_player_info(db_id, name, code, _response_id, dossier, *_rest):
    held = _pending.pop(db_id, [])
    # None (lookup failed or crashed) is not cached, so the next message asks again
    blocked = _is_bot(db_id, name, code, dossier)
    if blocked is not None:
        _verdicts[db_id] = blocked
    _finish(db_id, name, held, blocked)


@safe
def _on_timeout(db_id, name, held):
    if _pending.get(db_id) is held:
        del _pending[db_id]
        log('timeout id=%d name=%r, delivering %d held message(s)' % (db_id, name, len(held)))
        _release(held)


@safe
def _next_lookup():
    global _timer
    _timer = None
    if not _queue:
        return

    import BigWorld
    from PlayerEvents import g_playerEvents

    # requestPlayerInfo only exists on the hangar and silently drops
    # the request while the entity is changing
    player = BigWorld.player()
    if g_playerEvents.isPlayerEntityChanging or not hasattr(player, 'requestPlayerInfo'):
        _timer = BigWorld.callback(_NOT_IN_HANGAR_RETRY, _next_lookup)
        return

    db_id, name = _queue.pop(0)
    player.requestPlayerInfo(db_id, partial(_on_player_info, db_id, name))
    BigWorld.callback(_RESPONSE_TIMEOUT, partial(_on_timeout, db_id, name, _pending.get(db_id)))
    _timer = BigWorld.callback(_LOOKUP_INTERVAL, _next_lookup)


@safe
def _intercept(provider, jid, message):
    global _timer
    if not config.settings['enabled'] or message.isHistory() or not message.body:
        return False

    # Same fallbacks as the vanilla addMessage
    db_id = message.accountDBID or jid.getDatabaseID()
    name = message.accountName or jid.getNode()

    blocked = _verdicts.get(db_id)
    if blocked is not None:
        if blocked:
            _block(db_id, name, message)
        return blocked

    if db_id in _pending:
        _pending[db_id].append((provider, jid, message))
        return True

    _, exists = provider._searchChannel(jid)
    if exists is not None:
        return False

    from messenger.m_constants import USER_TAG

    contact = provider.usersStorage.getUser(db_id)
    if contact and USER_TAG.filterClosedContactsTags(contact.getTags()):
        return False

    _pending[db_id] = [(provider, jid, message)]
    _queue.append((db_id, name))
    log('stranger id=%d name=%r held' % (db_id, name))

    if _timer is None:
        import BigWorld
        _timer = BigWorld.callback(0.0, _next_lookup)
    return True


def _add_message(self, jid, message):
    # A crash in _intercept returns None, which delivers the message
    if _intercept(self, jid, message):
        return
    return _orig_add_message(self, jid, message)


def apply_patch():
    global _orig_add_message
    if _orig_add_message is not None:
        return

    from messenger.proto.xmpp.messages.chat_session import ChatSessionsProvider
    _orig_add_message = ChatSessionsProvider.addMessage
    ChatSessionsProvider.addMessage = _add_message


def remove_patch():
    global _orig_add_message, _timer
    if _orig_add_message is None:
        return

    import BigWorld
    from messenger.proto.xmpp.messages.chat_session import ChatSessionsProvider

    # Deliver what is still held instead of losing it
    for held in _pending.values():
        _release(held)
    _pending.clear()

    ChatSessionsProvider.addMessage = _orig_add_message
    _orig_add_message = None

    if _timer is not None:
        BigWorld.cancelCallback(_timer)
        _timer = None
    del _queue[:]
    _verdicts.clear()
