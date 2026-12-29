"""Системная часть: вариант для Mac проверяется и на Windows, вызовы самой macOS подменены."""
import ast
import unittest
from pathlib import Path
from types import SimpleNamespace as Fake
from unittest import mock

import system
from system import mac

REPORT = """Mach Virtual Memory Statistics: (page size of 16384 bytes)
Pages free:                               65536.
Pages active:                            300000.
Pages inactive:                          131072.
Pages speculative:                        65536.
Pages throttled:                              0.
Pages wired down:                        120000.
"Translation faults":                1234567890.
"""


class SystemTest(unittest.TestCase):
    def test_both_systems_offer_the_same(self):
        folder = Path(system.__file__).parent
        for name in ("mac", "windows"):
            tree = ast.parse((folder / f"{name}.py").read_text("utf-8"))
            have = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
            have |= {t.id for n in tree.body if isinstance(n, ast.Assign) for t in n.targets}
            have |= {n.target.id for n in tree.body if isinstance(n, ast.AnnAssign)}
            self.assertEqual(set(system.__all__) - {"MAC"} - have, set(), name)

    def test_mac_free_memory(self):
        self.assertAlmostEqual(mac.parse_free_memory(REPORT), 4.0, places=3)
        self.assertEqual(mac.parse_free_memory("непонятный ответ"), 4.0)
        with mock.patch.object(mac.subprocess, "run", side_effect=OSError):
            self.assertEqual(mac.free_memory_gb(), 4.0)

    def test_mac_commands_keep_names_whole(self):
        with mock.patch.object(mac.subprocess, "run") as run:
            mac.open_folder(Path("Музыка") / 'песни "мои"; ls')
            mac.message("Заголовок", 'Текст с "кавычками"')
        opened, shown = (call.args[0] for call in run.call_args_list)
        self.assertEqual(opened, ["/usr/bin/open", str(Path("Музыка") / 'песни "мои"; ls')])
        self.assertEqual(shown[-2:], ["Заголовок", 'Текст с "кавычками"'])

    def test_mac_window_leaves_room_for_menu_and_dock(self):
        free = Fake(size=Fake(width=1440.0, height=790.0))
        kit = Fake(NSScreen=Fake(screens=lambda: [Fake(visibleFrame=lambda: free)]))
        with mock.patch.dict("sys.modules", AppKit=kit):
            self.assertEqual(mac.window_room(None), (1420, 758))

    def test_mac_menu_words_are_known_to_pywebview(self):
        from webview.localization import original_localization

        self.assertEqual({k for k in original_localization if k.startswith("cocoa.")}, set(mac.WINDOW_WORDS))

    def test_this_system(self):
        self.assertGreater(system.free_memory_gb(), 0)
        self.assertTrue(system.music_folder().is_absolute())
        with system.running(installed=False):
            pass


if __name__ == "__main__":
    unittest.main()
