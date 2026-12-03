from block_bot_messages.log import log
from block_bot_messages import config
from block_bot_messages import patch
from block_bot_messages.util import safe


class BlockBotMessagesMod(object):

    @safe
    def init(self):
        config.init()
        patch.apply_patch()
        log('loaded')

    @safe
    def fini(self):
        patch.remove_patch()
        config.fini()
        log('unloaded')


g_blockBotMessagesMod = BlockBotMessagesMod()
