import tempfile
import unittest
from pathlib import Path
from tools.install_selkies_auto import install, patch_bundle, PREFIX, STATS, MARKER

BUNDLE = '''case"getStats";type:"serverSettings";type:"settings",settings:;isVideoPipelineActive;h264_crf;framerate;
f=window.location.pathname.endsWith("/")&&window.location.pathname.split("/")[1]||"webrtc",window.parent.postMessage({type:"stats",data:S},window.location.origin)'''
HTML = '<head><script id="fly-terminal-performance-profile-v1">old()</script><script type="module" crossorigin src="./assets/index-test.js"></script></head>'

class AutoInstall(unittest.TestCase):
    def test_regenerated_dashboard_and_repeated_install(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp); assets = root / 'assets'; assets.mkdir()
            source = root / 'source.js'; source.write_text('controller()')
            bundle = assets / 'index-test.js'; index = root / 'index.html'
            for boot in range(2):
                bundle.write_text(BUNDLE); index.write_text(HTML)
                digest = install(root, source)
                content = index.read_text(); code = bundle.read_text()
                self.assertIn(MARKER, content); self.assertNotIn('old()', content)
                self.assertIn('?v='+digest, content); self.assertIn('?fly_auto=', content)
                self.assertIn(PREFIX, code); self.assertIn(STATS, code)
                self.assertIn('window.parent!==window&&window.postMessage', code)
                self.assertEqual((root/'fly-fallback-auto.js').read_text(), 'controller()')
                install(root, source)
                self.assertEqual(content, index.read_text()); self.assertEqual(code, bundle.read_text())
    def test_unknown_bundle_refused(self):
        with self.assertRaises(RuntimeError):
            patch_bundle('unknown')

if __name__ == '__main__':
    unittest.main()
