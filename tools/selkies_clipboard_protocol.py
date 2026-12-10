"""Session-scoped, acknowledged X11 text clipboard transactions for Selkies."""
import asyncio
import base64
import binascii

MAX_BYTES = 8 * 1024 * 1024
CHUNK_BYTES = 256 * 1024
MAX_PARTS = MAX_BYTES // CHUNK_BYTES

class PasteSession:
    def __init__(self):
        self.reset()

    def reset(self):
        self.request_id = None
        self.parts = 0
        self.expected = 0
        self.buffer = bytearray()

    async def handle(self, message, handler):
        # All requests use the existing cw permission gate in Selkies.
        fields = message.split(",", 5)
        if len(fields) != 6:
            self.reset()
            return None
        _, _, request_id, part, count, payload = fields
        if not (0 < len(request_id) <= 64 and request_id.isalnum()):
            self.reset()
            return None
        result = f"fly_paste_result,{request_id},"
        try:
            part, count = int(part), int(count)
            if not (0 <= part < count <= MAX_PARTS):
                raise ValueError("invalid part")
            if handler.enable_clipboard not in ("true", "in"):
                raise ValueError("clipboard disabled")
            data = base64.b64decode(payload, validate=True)
            if not 0 < len(data) <= CHUNK_BYTES:
                raise ValueError("invalid chunk length")
            if part == 0:
                self.reset()
                self.request_id, self.expected = request_id, count
            if (self.request_id != request_id or self.expected != count
                    or part != self.parts or len(self.buffer) + len(data) > MAX_BYTES):
                raise ValueError("invalid sequence")
            self.buffer.extend(data)
            self.parts += 1
            if self.parts != self.expected:
                return None
            text = self.buffer.decode("utf-8", "strict")
            self.reset()
            return result + ("ok" if await apply_paste(handler, text) else "error")
        except (ValueError, UnicodeError, binascii.Error):
            self.reset()
            return result + "error"

async def apply_paste(handler, text):
    completed = asyncio.get_running_loop().create_future()

    async def apply():
        if completed.cancelled():
            return
        ok = False
        try:
            # Do not inject a shortcut when clipboard ownership could not be established.
            if not await handler.write_clipboard(text):
                return
            if completed.cancelled():
                return
            try:
                await handler.send_x11_keypress(65507, down=True)
                try:
                    await handler.send_x11_keypress(118, down=True)
                finally:
                    await handler.send_x11_keypress(118, down=False)
            finally:
                await handler.send_x11_keypress(65507, down=False)
            ok = True
        finally:
            if not completed.done():
                completed.set_result(ok)

    handler.keyboard_queue.put_nowait(("fly_clipboard_write", apply))
    try:
        return await asyncio.wait_for(completed, 5)
    except asyncio.TimeoutError:
        return False

async def copy_snapshot(handler):
    try:
        await asyncio.wait_for(handler.keyboard_queue.join(), 2)
        # X11 applications own their selection; give the application time to handle Ctrl+C.
        await asyncio.sleep(0.15)
        value, _ = await handler.read_clipboard(use_binary=False)
        if isinstance(value, str):
            return base64.b64encode(value.encode("utf-8")).decode("ascii")
    except asyncio.TimeoutError:
        pass
    return None
