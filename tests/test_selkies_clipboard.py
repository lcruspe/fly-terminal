"""Exercise the clipboard hook against a slow keyboard worker and the real deployed source."""
import ast
import asyncio
import base64
import logging
import os
import unittest
from pathlib import Path
from tools.patch_selkies_clipboard import patch_input

class ClipboardOrdering(unittest.IsolatedAsyncioTestCase):
    async def test_slow_write_precedes_paste(self):
        source = os.environ.get("SELKIES_INPUT_SOURCE")
        if not source:
            self.skipTest("Set SELKIES_INPUT_SOURCE to the patched image's input_handler.py")
        text = Path(source).read_text()
        self.assertEqual(patch_input(text), text)
        tree = ast.parse(text)
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and any(getattr(m, "name", "") == "_keyboard_worker" for m in n.body))
        methods = [n for n in cls.body if isinstance(n, ast.AsyncFunctionDef) and n.name in ("on_message", "_keyboard_worker")]
        ns = dict(asyncio=asyncio, base64=base64, logger_webrtc_input=logging.getLogger(),
                  _fly_terminal_keysym_to_cyrillic_text=lambda k: None)
        exec(compile(ast.Module(body=methods, type_ignores=[]), "<deployed-worker>", "exec"), ns)
        class Handler:
            is_wayland = False
            enable_clipboard = "true"
            MODIFIER_KEYSYMS = ACTION_MODIFIER_KEYSYMS = {65507}
            def __init__(self):
                self.keyboard_queue = asyncio.Queue()
                self.active_modifiers = set()
                self.atomically_typed_keys = set()
                self.events = []
            async def write_clipboard(self, text, mime_type="text/plain"):
                await asyncio.sleep(.08)
                self.events.append(("clipboard", text))
                return True
            async def send_x11_keypress(self, key, down):
                self.events.append((key, down))
            async def _fly_terminal_type_text_x11(self, text):
                self.events.append(("typed", text))
        Handler.on_message = ns["on_message"]
        Handler._keyboard_worker = ns["_keyboard_worker"]
        h = Handler()
        worker = asyncio.create_task(h._keyboard_worker())
        try:
            for text in ["Привет 🌍", "повтор"]:
                await h.on_message("cw," + base64.b64encode(text.encode()).decode())
                for message in ("kd,65507","kd,118","ku,118","ku,65507"):
                    await h.on_message(message)
            await asyncio.wait_for(h.keyboard_queue.join(), 3)
            self.assertEqual(h.events, [
                ("clipboard", "Привет 🌍"), (65507, True), (118, True), (118, False), (65507, False),
                ("clipboard", "повтор"), (65507, True), (118, True), (118, False), (65507, False)])
        finally:
            worker.cancel()
            await worker


from tools.selkies_clipboard_protocol import PasteSession, apply_paste


class ClipboardTransaction(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        class Handler:
            enable_clipboard = "true"
            def __init__(self):
                self.keyboard_queue = asyncio.Queue()
                self.events = []
                self.write_ok = True
            async def write_clipboard(self, text):
                self.events.append(("write", text))
                await asyncio.sleep(.01)
                return self.write_ok
            async def send_x11_keypress(self, key, down):
                self.events.append((key, down))
        self.handler = Handler()
        async def worker():
            while True:
                _, action = await self.handler.keyboard_queue.get()
                try:
                    await action()
                finally:
                    self.handler.keyboard_queue.task_done()
        self.worker = asyncio.create_task(worker())

    async def asyncTearDown(self):
        self.worker.cancel()
        try:
            await self.worker
        except asyncio.CancelledError:
            pass

    async def test_failed_write_never_pastes_stale_clipboard(self):
        self.handler.write_ok = False
        self.assertFalse(await apply_paste(self.handler, "new"))
        self.assertEqual(self.handler.events, [("write", "new")])

    async def test_split_unicode_and_ack(self):
        session = PasteSession()
        text = "Привет 🌍"
        raw = text.encode()
        def packet(i, part):
            return f"cw,flypaste,abc,{i},2," + base64.b64encode(part).decode()
        self.assertIsNone(await session.handle(packet(0, raw[:3]), self.handler))
        self.assertEqual(await session.handle(packet(1, raw[3:]), self.handler), "fly_paste_result,abc,ok")
        self.assertEqual(self.handler.events, [("write", text), (65507, True), (118, True), (118, False), (65507, False)])

    async def test_missing_chunk_and_disabled_clipboard(self):
        session = PasteSession()
        self.assertEqual(await session.handle("cw,flypaste,abc,1,2,YQ==",self.handler), "fly_paste_result,abc,error")
        self.handler.enable_clipboard = "out"
        self.assertEqual(await session.handle("cw,flypaste,def,0,1,YQ==",self.handler), "fly_paste_result,def,error")
        self.assertEqual(self.handler.events, [])
