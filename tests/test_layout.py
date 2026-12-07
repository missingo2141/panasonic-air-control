"""Runs on the Windows build runner; no login or real AC commands."""
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import control
from test_controls import make_device

@unittest.skipUnless(sys.platform=='win32' or os.environ.get('DISPLAY'),'Requires a desktop display')
class LayoutTests(unittest.TestCase):
    def test_tabs_and_status_fit_without_scrolling(self):
        import tkinter as tk
        with tempfile.TemporaryDirectory() as folder,patch.object(control,'CONFIG',Path(folder)/'settings.json'),patch.object(control.keyring,'get_password',return_value=None):
            root=tk.Tk(); app=control.App(root)
            try:
                device=make_device(); app.backend.devices=[device.info]
                app.unit['values']=['Test room']; app.unit.current(0)
                app.show(control.snapshot(device))
                root.update_idletasks()
                for tab in app.tabs.tabs():
                    app.tabs.select(tab); root.update_idletasks()
                    frame=root.nametowidget(tab)
                    self.assertGreaterEqual(frame.winfo_height(),frame.winfo_reqheight())
                bottom=app.status_label.winfo_rooty()+app.status_label.winfo_height()
                self.assertLessEqual(bottom,root.winfo_rooty()+root.winfo_height())
                def descendants(widget):
                    return [child for w in widget.winfo_children() for child in [w,*descendants(w)]]
                self.assertFalse(any('scrollbar' in w.winfo_class().lower() for w in descendants(root)))
            finally:
                app.close()
