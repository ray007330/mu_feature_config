# @file
# Copyright (c) Microsoft Corporation.
# SPDX-License-Identifier: BSD-2-Clause-Patent

from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

try:
    import tkinter
except ImportError as error:
    raise unittest.SkipTest(f"Tk is unavailable: {error}") from error

import ConfigEditor


class ConfigEditorWorkspaceTests(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tkinter.Tk()
        except tkinter.TclError as error:
            if "display" in str(error).lower():
                self.skipTest(f"Tk display is unavailable: {error}")
            raise
        self.addCleanup(self.root.destroy)
        self.root.withdraw()
        self.errors = []
        self.root.report_callback_exception = lambda _, error, tb: self.errors.append(error)
        self.addCleanup(lambda: self.assertEqual(self.errors, []))
        with ExitStack() as host:
            host.enter_context(patch.object(ConfigEditor.sys, "argv", ["ConfigEditor.py"]))
            for name in ("locate_smbios_entry", "get_schema_xml_hash_from_bios", "get_mfci_policy"):
                host.enter_context(patch.object(ConfigEditor.BoardMiscInfo, name, return_value=None))
            self.app = ConfigEditor.application(self.root)
        self.sample = Path(__file__).with_name("sampleschema.xml")

    def select(self, page):
        self.app.left.selection_set(page)
        self.root.update()

    def field(self, path):
        return next(w for w in self.app.right_grid.winfo_children() if self.app.get_object_name(w)[0] == path)

    def test_edit_navigate_and_round_trip(self):
        self.app.load_cfg_file(str(self.sample), 0, False)
        self.root.update()
        page = self.app.page_id
        namespace = page.split(".")[0]
        self.assertEqual(self.field(page + ".data[0]").get(), "1")
        self.field(page + ".data[0]").delete(0, "end")
        self.field(page + ".data[0]").insert(0, "9")

        scalar = namespace + ".INTEGER_KNOB"
        self.select(scalar)
        self.assertEqual(self.field(scalar).get(), "100")
        self.field(scalar).delete(0, "end")
        self.field(scalar).insert(0, "42")
        with TemporaryDirectory() as output:
            path = str(Path(output) / "settings.vl")
            with patch.object(self.app, "get_save_file_name", return_value=path):
                self.app.save_to_bin()
            self.app.load_cfg_file(str(self.sample), 0, True)
            self.root.update()
            self.assertEqual(self.field(page + ".data[0]").get(), "1")
            self.app.load_bin_file(path, print_diff=False)
            self.root.update()
            self.assertEqual(self.field(page + ".data[0]").get(), "9")
            self.assertEqual(self.field(page + ".data[1]").get(), "2")
            self.select(scalar)
            self.assertEqual(self.field(scalar).get(), "42")

    def test_search_across_namespaces_and_paginated_fields(self):
        self.app.page_size = 2
        self.app.load_cfg_file(str(self.sample), 0, False)
        self.root.update()
        page = self.app.page_id
        self.app.search_var.set("child Data")
        self.app.search_widget_label()
        self.root.update()
        self.assertEqual(self.app.match_label.cget("text"), "1/2")
        self.assertEqual(len({p.split(".")[0] for p in self.app.left.tag_has("highlight")}), 2)
        self.app.next_match.invoke()
        self.assertEqual(self.app.match_label.cget("text"), "2/2")
        self.app.previous_match.invoke()
        self.assertEqual(self.app.match_label.cget("text"), "1/2")

        self.app.search_var.set("mode")
        self.app.search_widget_label()
        self.root.update()
        self.assertEqual(self.app.current_page, 2)
        self.assertEqual(self.app.match_label.cget("text"), "1/1")
        self.assertEqual(self.field(page + ".mode").get(), "First Mode")
        self.app.previous_page(page)
        self.root.update()
        self.assertEqual(self.app.match_label.cget("text"), "No matches on page")
        self.assertTrue(self.app.next_match.instate(["disabled"]))

        self.app.load_cfg_file(str(self.sample.with_name("testschema.xml")), 0, True)
        self.root.update()
        self.assertFalse(self.app.left.tag_has("highlight"))
        self.assertEqual(self.app.search_var.get(), "")
        self.assertNotIn(page, self.app.page_list)
