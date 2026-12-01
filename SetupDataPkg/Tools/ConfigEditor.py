## @ ConfigEditor.py
#
# Copyright (c) 2018 - 2020, Intel Corporation. All rights reserved.<BR>
# SPDX-License-Identifier: BSD-2-Clause-Patent
#
##

import os
import sys
import base64
import datetime
import ctypes
from pathlib import Path

sys.dont_write_bytecode = True

import tkinter                                                  # noqa: E402
import tkinter.font as tkfont                                   # noqa: E402
import tkinter.ttk as ttk                                       # noqa: E402
import tkinter.messagebox as messagebox                         # noqa: E402
import tkinter.filedialog as filedialog                         # noqa: E402
from GenNCCfgData import CGenNCCfgData                          # noqa: E402
import WriteConfVarListToUefiVars as uefi_var_write             # noqa: E402
import ReadUefiVarsToConfVarList as uefi_var_read               # noqa: E402
import BoardMiscInfo                                            # noqa: E402
from VariableList import Schema                                 # noqa: E402
from CommonUtility import (                                     # noqa: E402
    bytes_to_value,
    bytes_to_bracket_str,
    value_to_bytes,
    array_str_to_value,
    get_xml_full_hash
)


SURFACE = "#ffffff"
WORKSPACE = "#edf2f5"
INK = "#172e3c"
MUTED = "#496171"
ACCENT = "#006c70"
MATCH = "#ffebad"


def configure_editor_style(root):
    style = ttk.Style(root)
    style.theme_use("clam")
    font = tkfont.nametofont("TkDefaultFont")
    family = font.actual("family")
    size = abs(font.actual("size"))
    style.configure(".", background=SURFACE, foreground=INK, font=font)
    style.configure("Workspace.TFrame", background=WORKSPACE)
    style.configure("Banner.TFrame", background=INK)
    style.configure("Banner.TLabel", background=INK, foreground=SURFACE, font=(family, size + 8, "bold"))
    style.configure("Brand.TLabel", background=INK, foreground="#a5dedd", font=(family, size, "bold"))
    style.configure("Section.TLabel", font=(family, size + 2, "bold"))
    style.configure("Caption.TLabel", foreground=MUTED)
    style.configure("Setting.TLabel", font=(family, size, "bold"))
    style.configure("Match.TLabel", background=MATCH, foreground=INK)
    style.configure("CurrentMatch.TLabel", background=ACCENT, foreground=SURFACE)
    style.configure("TPanedwindow", background=WORKSPACE)
    style.configure("TButton", padding=(9, 4), bordercolor="#bccbd2", lightcolor=SURFACE, darkcolor=SURFACE)
    style.configure("Accent.TButton", background=ACCENT, foreground=SURFACE, bordercolor=ACCENT,
                    lightcolor=ACCENT, darkcolor=ACCENT, padding=(14, 6))
    style.map("Accent.TButton", background=[("pressed", "#004e50"), ("active", "#005d60")])
    style.configure("TEntry", padding=5, fieldbackground=SURFACE, bordercolor="#acbec7")
    style.configure("TCombobox", padding=5, bordercolor="#acbec7")
    style.map("TCombobox", fieldbackground=[("readonly", SURFACE)])
    for control in ("TEntry", "TCombobox"):
        style.map(control, bordercolor=[("focus", ACCENT)])
    style.configure("TScrollbar", background="#d4dfe3", troughcolor=WORKSPACE,
                    bordercolor=WORKSPACE, arrowcolor=MUTED, lightcolor="#d4dfe3", darkcolor="#d4dfe3")
    style.configure("Treeview", background=SURFACE, fieldbackground=SURFACE,
                    rowheight=font.metrics("linespace") + 10)
    style.map("Treeview", background=[("selected", ACCENT)], foreground=[("selected", SURFACE)])
    style.configure("Custom.Treeview.Heading", foreground=INK, font=(family, size, "bold"))


def ask_yes_no(prompt):
    result = messagebox.askyesno("Question", prompt)
    return result


class create_tool_tip(object):
    """
    create a tooltip for a given widget
    """

    in_progress = False

    def __init__(self, widget, text=""):
        self.top_win = None
        self.widget = widget
        self.text = text
        self.widget.bind("<Enter>", self.enter)
        self.widget.bind("<Leave>", self.leave)
        self.config_xml_path = None

    def enter(self, event=None):
        if self.in_progress:
            return
        if self.widget.winfo_class() == "Treeview":
            # Only show help when cursor is on row header.
            rowid = self.widget.identify_row(event.y)
            if rowid != "":
                return
        cursor = self.widget.winfo_pointerxy()
        x = self.widget.winfo_rootx() + 35
        y = self.widget.winfo_rooty() + 20
        if cursor[1] > y and cursor[1] < y + 20:
            y += 20

        # creates a toplevel window
        self.top_win = tkinter.Toplevel(self.widget)
        # Leaves only the label and removes the app window
        self.top_win.wm_overrideredirect(True)
        self.top_win.wm_geometry("+%d+%d" % (x, y))
        label = tkinter.Message(
            self.top_win,
            text=self.text,
            justify="left",
            background=INK,
            foreground=SURFACE,
            relief="solid",
            borderwidth=1,
            font="TkDefaultFont",
            width=360,
            padx=8,
            pady=6,
        )
        label.pack(ipadx=1)
        self.in_progress = True

    def leave(self, event=None):
        if self.top_win:
            self.top_win.destroy()
            self.in_progress = False


class validating_entry(tkinter.Entry):
    def __init__(self, master, **kw):
        tkinter.Entry.__init__(*(self, master), **kw)
        self.parent = master
        self.old_value = ""
        self.last_value = ""
        self.variable = tkinter.StringVar()
        self.variable.trace("w", self.callback)
        self.config(textvariable=self.variable)
        self.config(background=SURFACE, foreground=INK)
        self.bind("<Return>", self.move_next)
        self.bind("<Tab>", self.move_next)
        self.bind("<Escape>", self.cancel)
        for each in ["BackSpace", "Delete"]:
            self.bind("<%s>" % each, self.ignore)
        self.display(None)

    def ignore(self, even):
        return "break"

    def move_next(self, event):
        if self.row < 0:
            return
        row, col = self.row, self.col
        txt, row_id, col_id = self.parent.get_next_cell(row, col)
        self.display(txt, row_id, col_id)
        return "break"

    def cancel(self, event):
        self.variable.set(self.old_value)
        self.display(None)

    def display(self, txt, row_id="", col_id=""):
        if txt is None:
            self.row = -1
            self.col = -1
            self.place_forget()
        else:
            row = int("0x" + row_id[1:], 0) - 1
            col = int(col_id[1:]) - 1
            self.row = row
            self.col = col
            self.old_value = txt
            self.last_value = txt
            x, y, width, height = self.parent.bbox(row_id, col)
            self.place(x=x, y=y, w=width)
            self.variable.set(txt)
            self.focus_set()
            self.icursor(0)

    def callback(self, *Args):
        cur_val = self.variable.get()
        new_val = self.validate(cur_val)
        if new_val is not None and self.row >= 0:
            self.last_value = new_val
            self.parent.set_cell(self.row, self.col, new_val)
        self.variable.set(self.last_value)

    def validate(self, value):
        if len(value) > 0:
            try:
                int(value, 16)
            except Exception:
                return None

        # Normalize the cell format
        self.update()
        cell_width = self.winfo_width()
        max_len = custom_table.to_byte_length(cell_width) * 2
        cur_pos = self.index("insert")
        if cur_pos == max_len + 1:
            value = value[-max_len:]
        else:
            value = value[:max_len]
        if value == "":
            value = "0"
        fmt = "%%0%dX" % max_len
        return fmt % int(value, 16)


class custom_table(ttk.Treeview):
    _Padding = 20
    _Char_width = 6

    def __init__(self, parent, col_hdr, bins):
        cols = len(col_hdr)

        col_byte_len = []
        for col in range(cols):  # Columns
            col_byte_len.append(int(col_hdr[col].split(":")[1]))

        byte_len = sum(col_byte_len)
        rows = (len(bins) + byte_len - 1) // byte_len

        self.rows = rows
        self.cols = cols
        self.col_byte_len = col_byte_len
        self.col_hdr = col_hdr

        self.size = len(bins)
        self.last_dir = ""

        ttk.Treeview.__init__(
            self,
            parent,
            height=rows,
            columns=[""] + col_hdr,
            show="headings",
            style="Custom.Treeview",
            selectmode="none",
        )
        self.bind("<Button-1>", self.click)
        self.bind("<FocusOut>", self.focus_out)
        self.entry = validating_entry(self, width=4, justify=tkinter.CENTER)

        self.heading(0, text="LOAD")
        self.column(0, width=60, stretch=0, anchor=tkinter.CENTER)

        for col in range(cols):  # Columns
            text = col_hdr[col].split(":")[0]
            byte_len = int(col_hdr[col].split(":")[1])
            self.heading(col + 1, text=text)
            self.column(
                col + 1,
                width=self.to_cell_width(byte_len),
                stretch=0,
                anchor=tkinter.CENTER,
            )

        idx = 0
        for row in range(rows):  # Rows
            text = "%04X" % (row * len(col_hdr))
            vals = ["%04X:" % (cols * row)]
            for col in range(cols):  # Columns
                if idx >= len(bins):
                    break
                byte_len = int(col_hdr[col].split(":")[1])
                value = bytes_to_value(bins[idx: idx + byte_len])
                hex = ("%%0%dX" % (byte_len * 2)) % value
                vals.append(hex)
                idx += byte_len
            self.insert("", "end", values=tuple(vals))
            if idx >= len(bins):
                break

    @staticmethod
    def to_cell_width(byte_len):
        return byte_len * 2 * custom_table._Char_width + custom_table._Padding

    @staticmethod
    def to_byte_length(cell_width):
        return (cell_width - custom_table._Padding) // (2 * custom_table._Char_width)

    def focus_out(self, event):
        self.entry.display(None)

    def refresh_bin(self, bins):
        if not bins:
            return

        # Reload binary into widget
        bin_len = len(bins)
        for row in range(self.rows):
            iid = self.get_children()[row]
            for col in range(self.cols):
                idx = row * sum(self.col_byte_len) + sum(self.col_byte_len[:col])
                byte_len = self.col_byte_len[col]
                if idx + byte_len <= self.size:
                    byte_len = int(self.col_hdr[col].split(":")[1])
                    if idx + byte_len > bin_len:
                        val = 0
                    else:
                        val = bytes_to_value(bins[idx: idx + byte_len])
                    hex_val = ("%%0%dX" % (byte_len * 2)) % val
                    self.set(iid, col + 1, hex_val)

    def get_cell(self, row, col):
        iid = self.get_children()[row]
        txt = self.item(iid, "values")[col]
        return txt

    def get_next_cell(self, row, col):
        rows = self.get_children()
        col += 1
        if col > self.cols:
            col = 1
            row += 1
        cnt = row * sum(self.col_byte_len) + sum(self.col_byte_len[:col])
        if cnt > self.size:
            # Reached the last cell, so roll back to beginning
            row = 0
            col = 1

        txt = self.get_cell(row, col)
        row_id = rows[row]
        col_id = "#%d" % (col + 1)
        return (txt, row_id, col_id)

    def set_cell(self, row, col, val):
        iid = self.get_children()[row]
        self.set(iid, col, val)

    def load_bin(self):
        # Load binary from file
        path = filedialog.askopenfilename(
            initialdir=self.last_dir,
            title="Load variable list file",
            filetypes=(("variable list files", "*.vl"), ("variable list files", "*.vl")),
        )
        if path:
            self.last_dir = os.path.dirname(path)
            fd = open(path, "rb")
            bins = bytearray(fd.read())[: self.size]
            fd.close()
            bins.extend(b"\x00" * (self.size - len(bins)))
            return bins

        return None

    def click(self, event):
        row_id = self.identify_row(event.y)
        col_id = self.identify_column(event.x)
        if row_id == "" and col_id == "#1":
            # Clicked on "LOAD" cell
            bins = self.load_bin()
            self.refresh_bin(bins)
            return

        if col_id == "#1":
            # Clicked on column 1 (Offset column)
            return

        item = self.identify("item", event.x, event.y)
        if not item or not col_id:
            # Not clicked on valid cell
            return

        # Clicked cell
        row = int("0x" + row_id[1:], 0) - 1
        col = int(col_id[1:]) - 1
        if row * self.cols + col > self.size:
            return

        vals = self.item(item, "values")
        if col < len(vals):
            txt = self.item(item, "values")[col]
            self.entry.display(txt, row_id, col_id)

    def get(self):
        bins = bytearray()
        row_ids = self.get_children()
        for row_id in row_ids:
            row = int("0x" + row_id[1:], 0) - 1
            for col in range(self.cols):
                idx = row * sum(self.col_byte_len) + sum(self.col_byte_len[:col])
                byte_len = self.col_byte_len[col]
                if idx + byte_len > self.size:
                    break
                hex = self.item(row_id, "values")[col + 1]
                values = value_to_bytes(
                    int(hex, 16) & ((1 << byte_len * 8) - 1), byte_len
                )
                bins.extend(values)
        return bins


class state:
    def __init__(self):
        self.state = False

    def set(self, value):
        self.state = value

    def get(self):
        return self.state


class cfg_data:
    def __init__(self):
        self.cfg_data_obj = None
        self.org_cfg_data_bin = None
        self.config_type = ''
        self.profile_values = {}


class application(ttk.Frame):
    def __init__(self, master=None):
        root = master
        self.debug = True
        self.config_xml_path = None
        self.page_id = ""
        self.page_list = {}
        self.conf_list = {}
        self.field_widgets = {}
        self.in_left = state()
        self.in_right = state()
        self.cfg_data_list = {}
        # this maps page id to cfg_data index, needed for when user changes pages
        # self.page_cfg_map[page_id] = cfg_data_idx
        self.page_cfg_map = {}
        self.bios_schema_xml_hash = None
        # Pagination Setup
        self.page_size = 500   # Number of items per page, this should be <= 532 in current version
        self.current_page = 0  # Initial page
        self.total_pages = 0   # Default value

        # Check if current directory contains a file with a .yaml extension
        # if not default self.last_dir to a Platform directory where it is
        # easier to locate *BoardPkg\CfgData\*Def.yaml files
        self.last_dir = "."
        if not any(fname.endswith(".yaml") for fname in os.listdir(".")):
            platform_path = (
                Path(os.path.realpath(__file__)).parents[2].joinpath("Platform")
            )
            if platform_path.exists():
                self.last_dir = platform_path

        configure_editor_style(root)
        super().__init__(master, style="Workspace.TFrame")
        self.pack(fill="both", expand=True)

        self.menu_string = [
            'Save Full Config Data to Binary',
            'Save Config Changes to Binary',
            'Load Config Data from Binary',
            'Save Full Config Data to SVD File',
            'Save Config Changes to SVD File',
            'Load Config from SVD File',
            'Save Full Config Data to Change File',
            'Save Config Changes to Change File',
            'Load Config from Change File',
            'Show XML Default Differences',
        ]

        self.variable_menu_string = [
            'Load Runtime Variables from system',
            'Save Runtime Variables to system',
            'Delete Runtime Variables to system',
        ]

        self.xml_specific_setting = [
            'Save Config Changes to Binary'
        ]

        root.geometry(f"{min(1200, root.winfo_screenwidth())}x{min(800, root.winfo_screenheight() - 80)}")
        self.build_workspace()

        menubar = tkinter.Menu(root)
        file_menu = tkinter.Menu(menubar, tearoff=0)
        file_menu.add_command(
            label="Open Config file...", command=self.load_from_ml
        )
        file_menu.add_command(
            label="Open Config file and Clear Old Config", command=self.load_from_ml_and_clear
        )
        file_menu.add_separator()
        file_menu.add_command(
            label=self.menu_string[0], command=self.save_to_bin, state="disabled"
        )
        file_menu.add_command(
            label=self.menu_string[1], command=self.save_delta_to_bin, state="disabled"
        )
        file_menu.add_command(
            label=self.menu_string[2], command=self.load_from_bin, state="disabled"
        )
        file_menu.add_separator()
        file_menu.add_command(
            label=self.menu_string[3], command=self.save_full_to_svd, state="disabled"
        )
        file_menu.add_command(
            label=self.menu_string[4], command=self.save_delta_to_svd, state="disabled"
        )
        file_menu.add_command(
            label=self.menu_string[5], command=self.load_from_svd, state="disabled"
        )
        file_menu.add_separator()
        file_menu.add_command(
            label=self.menu_string[6], command=self.save_full_to_delta, state="disabled"
        )
        file_menu.add_command(
            label=self.menu_string[7], command=self.save_to_delta, state="disabled"
        )
        file_menu.add_command(
            label=self.menu_string[8], command=self.load_from_delta, state="disabled"
        )

        file_menu.add_separator()
        file_menu.add_command(
            label=self.menu_string[9], command=self.show_xml_default_differences, state="disabled"
        )
        file_menu.add_command(label="About", command=self.about)
        menubar.add_cascade(label="File", menu=file_menu)
        self.file_menu = file_menu

        self.admin_mode = False
        if os.name == 'nt' and ctypes.windll.shell32.IsUserAnAdmin():
            self.admin_mode = True
        elif os.name == 'posix' and os.getuid() == 0:
            self.admin_mode = True

        if self.admin_mode:
            # Variable Menu
            variable_menu = tkinter.Menu(menubar, tearoff=0)
            variable_menu.add_command(
                label=self.variable_menu_string[0], command=self.load_variable_runtime, state="disabled"
            )
            variable_menu.add_command(
                label=self.variable_menu_string[1], command=self.set_variable_runtime, state="disabled"
            )
            variable_menu.add_command(
                label=self.variable_menu_string[2], command=self.del_all_variable_runtime, state="disabled"
            )
            menubar.add_cascade(label="Variables", menu=variable_menu)
            self.variable_menu = variable_menu

        root.config(menu=menubar)

        # Checking if we are in Manufacturing mode
        Manufacturing_enabled = 0
        bios_info_smbios_data = BoardMiscInfo.locate_smbios_entry(0)
        # Check if we have the SMBIOS data in the first entry
        if bios_info_smbios_data is not None:
            bios_info_smbios_data = bios_info_smbios_data[0]
            if (bios_info_smbios_data != []):
                char_ext2_data = bios_info_smbios_data[0x13]
                Manufacturing_enabled = (char_ext2_data & (0x1 << 6)) >> 6
                print(f"Manufacturing : {Manufacturing_enabled:02X}")

        self.bios_schema_xml_hash = BoardMiscInfo.get_schema_xml_hash_from_bios()

        # get mfci policy
        mfci_policy_result = BoardMiscInfo.get_mfci_policy()
        self.system_info.configure(
            text=(f"Admin: {'Yes' if self.admin_mode else 'No'}    "
                  f"Manufacturing mode: {Manufacturing_enabled}    MFCI policy: {mfci_policy_result}")
        )

        idx = 0

        if len(sys.argv) > 1:
            path = sys.argv[1]
            if not path.endswith('.xml'):
                messagebox.showerror('LOADING ERROR', "Unsupported file '%s' !" % path)
                return
            else:
                self.load_cfg_file(path, idx, False)

        for i in range(2, len(sys.argv)):
            idx += 1
            path = sys.argv[i]
            if path.endswith(".csv"):
                self.load_delta_file(path)
            elif path.endswith(".vl"):
                self.load_bin_file(path, True)
            elif path.endswith(".xml"):
                self.load_cfg_file(path, idx, False)
            else:
                messagebox.showerror("LOADING ERROR", "Unsupported file '%s' !" % path)
                return

        if getattr(sys, "frozen", False) and hasattr(sys, '_MEIPASS'):
            # The application is frozen, pre-populate collected definition files
            print("Running bundled ConfigEditor! Load pre-populated definition files.\n")

            bundle_dir = sys._MEIPASS

            # The collected definitions will be put under "ConfDefinitions" folder in the bundle directory
            for subdir, _, files in os.walk(os.path.join(bundle_dir, "ConfDefinitions")):
                for file in files:
                    sub_path = os.path.join(subdir, file)
                    if sub_path.endswith(".xml"):
                        idx += 1
                        self.load_cfg_file(sub_path, idx, False)

    def build_workspace(self):
        self.columnconfigure(0, weight=1)
        self.rowconfigure(2, weight=1)

        banner = ttk.Frame(self, padding=(18, 12), style="Banner.TFrame")
        banner.grid(row=0, column=0, sticky="ew")
        banner.columnconfigure(0, weight=1)
        ttk.Label(banner, text="PROJECT MU", style="Brand.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(banner, text="Configuration Editor", style="Banner.TLabel").grid(row=1, column=0, sticky="w")
        ttk.Button(banner, text="Open XML...", command=self.load_from_ml, style="Accent.TButton").grid(
            row=0, column=1, rowspan=2)

        toolbar = ttk.Frame(self, padding=(12, 8))
        toolbar.grid(row=1, column=0, sticky="ew", padx=12, pady=(10, 0))
        toolbar.columnconfigure(1, weight=1)
        ttk.Label(toolbar, text="Find setting", style="Setting.TLabel").grid(row=0, column=0, padx=(0, 8))
        self.search_term = ""
        self.current_matches = []
        self.current_match_index = -1
        self.search_var = tkinter.StringVar()
        self.search_entry = ttk.Entry(toolbar, textvariable=self.search_var, width=12)
        self.search_entry.grid(row=0, column=1, sticky="ew")
        self.search_entry.bind("<Return>", lambda event: self.search_widget_label())
        self.search_entry.bind("<Escape>", lambda event: self.clear_search())
        modifier = "Command" if self.tk.call("tk", "windowingsystem") == "aqua" else "Control"
        self.master.bind(f"<{modifier}-f>", self.focus_search)
        ttk.Button(toolbar, text="Find", width=5, command=self.search_widget_label).grid(row=0, column=2, padx=4)
        self.match_label = ttk.Label(toolbar, text="", style="Caption.TLabel")
        self.match_label.grid(row=0, column=3, padx=4)
        self.previous_match = ttk.Button(toolbar, text="Previous", command=self.search_previous, state="disabled")
        self.previous_match.grid(row=0, column=4)
        self.next_match = ttk.Button(toolbar, text="Next", command=self.search_next, state="disabled")
        self.next_match.grid(row=0, column=5, padx=4)
        ttk.Button(toolbar, text="Clear", command=self.clear_search).grid(row=0, column=6)

        paned = ttk.Panedwindow(self, orient="horizontal")
        paned.grid(row=2, column=0, sticky="nsew", padx=12, pady=10)
        explorer = ttk.Frame(paned, padding=12)
        explorer.columnconfigure(0, weight=1)
        explorer.rowconfigure(1, weight=1)
        ttk.Label(explorer, text="Configuration pages", style="Section.TLabel").grid(
            row=0, column=0, sticky="w", pady=(0, 8))
        self.left = ttk.Treeview(explorer, show="tree", selectmode="browse")
        self.left.column("#0", width=240)
        self.left.grid(row=1, column=0, sticky="nsew")
        self.tree_scroll = ttk.Scrollbar(explorer, orient="vertical", command=self.left.yview)
        self.tree_scroll.grid(row=1, column=1, sticky="ns")
        tree_x = ttk.Scrollbar(explorer, orient="horizontal", command=self.left.xview)
        tree_x.grid(row=2, column=0, sticky="ew")
        self.left.configure(yscrollcommand=self.tree_scroll.set, xscrollcommand=tree_x.set)
        self.left.tag_configure("highlight", background=MATCH, foreground=INK)
        self.left.bind("<<TreeviewSelect>>", self.on_config_page_select_change)
        self.left.bind("<Enter>", lambda e: self.in_left.set(True))
        self.left.bind("<Leave>", lambda e: self.in_left.set(False))
        self.left.bind("<MouseWheel>", self.on_tree_scroll)
        paned.add(explorer, weight=1)

        self.frame_right = ttk.Frame(paned, padding=12)
        self.frame_right.columnconfigure(0, weight=1)
        self.frame_right.rowconfigure(1, weight=1)
        self.page_heading = ttk.Label(self.frame_right, text="Settings", style="Section.TLabel")
        self.page_heading.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        self.conf_canvas = tkinter.Canvas(self.frame_right, bg=SURFACE, highlightthickness=0)
        self.conf_canvas.grid(row=1, column=0, sticky="nsew")
        self.page_scroll = ttk.Scrollbar(self.frame_right, orient="vertical", command=self.conf_canvas.yview)
        self.page_scroll.grid(row=1, column=1, sticky="ns")
        self.conf_canvas.configure(yscrollcommand=self.page_scroll.set)
        self.right_grid = ttk.Frame(self.conf_canvas)
        self.right_grid.columnconfigure(0, weight=2, uniform="field")
        self.right_grid.columnconfigure(1, weight=3, uniform="field")
        self.form_window = self.conf_canvas.create_window(0, 0, window=self.right_grid, anchor="nw")
        self.conf_canvas.bind("<Configure>", self.on_canvas_configure)
        self.right_grid.bind("<Configure>", self.update_page_scroll_bar)
        self.conf_canvas.bind("<Enter>", lambda e: self.in_right.set(True))
        self.conf_canvas.bind("<Leave>", lambda e: self.in_right.set(False))
        self.conf_canvas.bind_all("<MouseWheel>", self.on_page_scroll)
        paned.add(self.frame_right, weight=3)
        ttk.Label(self.right_grid, text="Open a configuration XML to view and edit its settings.",
                  style="Caption.TLabel").grid(row=0, column=0, columnspan=2, sticky="w")

        activity = ttk.Frame(self, padding=(12, 8))
        activity.grid(row=3, column=0, sticky="ew", padx=12, pady=(0, 10))
        activity.columnconfigure(1, weight=1)
        ttk.Label(activity, text="Activity", style="Section.TLabel").grid(row=0, column=0, sticky="w")
        self.system_info = ttk.Label(activity, style="Caption.TLabel")
        self.system_info.grid(row=0, column=1, sticky="e")
        self.status = tkinter.Text(activity, height=4, width=1, wrap="word", borderwidth=0, highlightthickness=0,
                                   background=SURFACE, foreground=INK, font="TkFixedFont", state="disabled")
        self.status.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(5, 0))
        log_scroll = ttk.Scrollbar(activity, orient="vertical", command=self.status.yview)
        log_scroll.grid(row=1, column=2, sticky="ns")
        self.status.configure(yscrollcommand=log_scroll.set)

    def focus_search(self, event):
        self.search_entry.focus_set()
        self.search_entry.selection_range(0, "end")
        return "break"

    def search_widget_label(self):
        self.clear_search(clear_search_bar=False)
        term = self.search_var.get().strip().casefold()
        if not term:
            return
        pages = [page_id for page_id, items in self.page_list.items()
                 if any(term in self.setting_caption(item).casefold() for item in items if item["inst"].leaf)]
        if not pages:
            self.match_label.configure(text="No matches")
            return
        self.search_term = term
        for page_id in pages:
            self.left.item(page_id, tags=("highlight",))
            self.left.see(page_id)
        self.left.see(pages[0])
        self.left.selection_set(pages[0])
        self.left.focus(pages[0])

    def clear_search(self, clear_search_bar=True):
        if clear_search_bar:
            self.search_var.set('')
        for page_id in self.left.tag_has("highlight"):
            self.left.item(page_id, tags=())
        for label in self.current_matches:
            label.configure(style="Setting.TLabel")
        self.search_term = ""
        self.current_matches = []
        self.current_match_index = -1
        self.match_label.config(text="")
        self.previous_match.state(["disabled"])
        self.next_match.state(["disabled"])

    def highlight_label(self):
        self.current_matches = [
            label for label in self.field_widgets
            if label.winfo_manager() == "grid" and self.search_term in label.cget("text").casefold()
        ]

        for widget in self.current_matches:
            widget.configure(style="Match.TLabel")

        if self.current_matches:
            self.current_match_index = 0
            if len(self.current_matches) > 1:
                self.previous_match.state(["!disabled"])
                self.next_match.state(["!disabled"])
            self.highlight_current_entry()
        else:
            self.match_label.config(text="No matches on page")

    def highlight_current_entry(self):
        if not self.current_matches:
            return

        current_widget = self.current_matches[self.current_match_index]
        current_widget.configure(style="CurrentMatch.TLabel")
        entry_widget = self.field_widgets[current_widget]

        if hasattr(entry_widget, 'selection_range'):
            entry_value = entry_widget.get()
            entry_widget.selection_range(0, len(entry_value))
            entry_widget.focus_set()

        self.conf_canvas.update_idletasks()
        widget_y = current_widget.winfo_y()
        new_scroll = max(0, min(1, widget_y / self.right_grid.winfo_height()))
        self.conf_canvas.yview_moveto(new_scroll)

        self.match_label.config(text=f"{self.current_match_index + 1}/{len(self.current_matches)}")

    def search_previous(self):
        if not self.current_matches:
            return

        self.current_matches[self.current_match_index].configure(style="Match.TLabel")
        self.current_match_index = (self.current_match_index - 1) % len(self.current_matches)
        self.highlight_current_entry()

    def search_next(self):
        if not self.current_matches:
            return

        self.current_matches[self.current_match_index].configure(style="Match.TLabel")
        self.current_match_index = (self.current_match_index + 1) % len(self.current_matches)
        self.highlight_current_entry()

    def set_object_name(self, widget, name, file_id):
        self.conf_list[id(widget)] = (name, file_id)

    def get_object_name(self, widget):
        if id(widget) in self.conf_list:
            return self.conf_list[id(widget)]
        else:
            return None, None

    def limit_entry_size(self, variable, limit):
        value = variable.get()
        if len(value) > limit:
            variable.set(value[:limit])

    def on_canvas_configure(self, event):
        self.conf_canvas.itemconfigure(self.form_window, width=event.width)
        for label in self.field_widgets:
            label.configure(wraplength=max(1, event.width * 2 // 5 - 12))

    def on_tree_scroll(self, event):
        if not self.in_left.get() and self.in_right.get():
            # This prevents scroll event from being handled by both left and
            # right frame at the same time.
            self.on_page_scroll(event)
            return "break"

    def on_page_scroll(self, event):
        if self.in_right.get():
            # Only scroll when it is in active area
            min, max = self.page_scroll.get()
            if not ((min == 0.0) and (max == 1.0)):
                self.conf_canvas.yview_scroll(-1 * int(event.delta / 120), "units")

    def update_visibility_for_widget(self, widget, args):

        visible = True
        item = self.get_config_data_item_from_widget(widget, True)
        if item is None:
            return visible
        elif not item:
            return visible

        file_id = self.get_object_name(widget)[1]

        result = 1
        if 'condition' in item and item['condition']:
            result = self.evaluate_condition(item, file_id)
            if result == 2:
                # Gray
                if not isinstance(widget, custom_table):
                    widget.configure(state="disabled")
            elif result == 0:
                # Hide
                visible = False
                widget.grid_remove()
            else:
                # Show
                widget.grid()
                if not isinstance(widget, custom_table):
                    widget.configure(state="normal")

        return visible

    def update_widgets_visibility_on_page(self):
        self.walk_widgets_in_layout(self.right_grid, self.update_visibility_for_widget)

    def combo_select_changed(self, event):
        self.update_config_data_from_widget(event.widget, None)
        self.update_widgets_visibility_on_page()

    def edit_num_finished(self, event):
        widget = event.widget
        item = self.get_config_data_item_from_widget(widget)
        if not item:
            return
        parts = item["type"].split(",")
        file_id = self.get_object_name(widget)[1]
        if len(parts) > 3:
            min = parts[2].lstrip()[1:]
            max = parts[3].rstrip()[:-1]
            min_val = array_str_to_value(min)
            max_val = array_str_to_value(max)
            text = widget.get()
            if "," in text:
                text = "{ %s }" % text
            try:
                value = array_str_to_value(text)
                if value < min_val or value > max_val:
                    raise Exception("Invalid input!")
                self.set_config_item_value(item, text, file_id)
            except Exception:
                pass

            text = item["value"].strip("{").strip("}").strip()
            widget.delete(0, tkinter.END)
            widget.insert(0, text)

        self.update_widgets_visibility_on_page()

    def update_page_scroll_bar(self, event=None):
        self.conf_canvas.config(scrollregion=self.conf_canvas.bbox("all"))

    def on_config_page_select_change(self, event):
        self.update_config_data_on_page()
        sel = self.left.selection()
        if len(sel) > 0:
            page_id = sel[0]
            if event is not None:
                self.current_page = 0
                if self.search_term:
                    _, items = self.get_page_contents(page_id)
                    first = next((i for i, item in enumerate(items) if item["inst"].leaf
                                  and self.search_term in self.setting_caption(item).casefold()), 0)
                    self.current_page = first // self.page_size
            self.build_config_data_page(page_id)

    def walk_widgets_in_layout(self, parent, callback_function, args=None):
        for widget in parent.winfo_children():
            callback_function(widget, args)

    def clear_widgets_inLayout(self, parent=None):
        if parent is None:
            parent = self.right_grid

        for widget in parent.winfo_children():
            widget.destroy()

        self.conf_list.clear()
        self.field_widgets.clear()
        self.current_matches = []
        self.current_match_index = -1
        self.match_label.configure(text="")
        self.previous_match.state(["disabled"])
        self.next_match.state(["disabled"])

    def build_config_page_tree(self, cfg_page, parent, file_id, depth=1):
        font = tkfont.nametofont("TkDefaultFont")
        min_width = self.left.column("#0", "minwidth")
        for page in cfg_page["child"]:
            page_id = next(iter(page))
            # Put CFG items into related page list
            self.page_cfg_map[page_id] = file_id
            self.page_list[page_id] = self.cfg_data_list[file_id].cfg_data_obj.get_cfg_list(page_id)
            self.page_list[page_id].sort(key=lambda x: x["order"])
            page_name = self.cfg_data_list[file_id].cfg_data_obj.get_page_title(page_id)
            min_width = max(min_width, font.measure(page_name) + (depth + 1) * 20)
            child = self.left.insert(
                parent, "end", iid=page_id, text=page_name, value=0
            )
            if page[page_id]["child"]:
                self.build_config_page_tree(page[page_id], child, file_id, depth + 1)
        self.left.column("#0", minwidth=max(min_width, self.left.column("#0", "minwidth")))

    def is_config_data_loaded(self):
        return True if len(self.page_list) else False

    def set_current_config_page(self, page_id):
        self.page_id = page_id

    def get_current_config_page(self):
        return self.page_id

    def get_current_config_data(self):
        page_id = self.get_current_config_page()
        if page_id in self.page_list:
            return self.page_list[page_id]
        else:
            return []

    def get_page_contents(self, page_id):
        items = self.page_list[page_id]
        # A structured knob has a root and a type header for the same path.
        # Scalar knobs have neither header: their first item is the editor.
        if len(items) >= 2 and items[0]["path"] == items[1]["path"]:
            items = items[1:]
        header = None
        if items and items[0]["type"] == "STRUCT_KNOB":
            header, items = items[0], items[1:]
        return header, [item for item in items if item["type"] != "ARRAY_KNOB"]

    def build_config_data_page(self, page_id):
        self.clear_widgets_inLayout()
        self.set_current_config_page(page_id)
        self.page_heading.configure(text=self.left.item(page_id, "text"))
        self.conf_canvas.yview_moveto(0)
        header, items = self.get_page_contents(page_id)
        self.total_pages = (len(items) + self.page_size - 1) // self.page_size
        self.current_page = min(self.current_page, max(0, self.total_pages - 1))
        if not header and not items:
            ttk.Label(self.right_grid, text="Select a setting in the configuration tree.",
                      style="Caption.TLabel").grid(row=0, column=0, columnspan=2, sticky="w")
            return

        row = 0
        if self.total_pages > 1:
            self.add_pagination_controls(page_id)
            row += 1

        if header:
            if header["name"] != self.page_heading.cget("text"):
                self.add_config_item(header, row, self.page_cfg_map[page_id])
            elif header["help"]:
                ttk.Label(self.right_grid, text=header["help"], style="Caption.TLabel", wraplength=420).grid(
                    row=row, column=0, columnspan=2, sticky="w", pady=(0, 6))
            row += 1

        page_start = self.current_page * self.page_size
        for item in items[page_start:page_start + self.page_size]:
            self.add_config_item(item, row, self.page_cfg_map[page_id])
            row += 2

        self.update_widgets_visibility_on_page()

        if self.search_term:
            self.highlight_label()

    # Add pagination controls to navigate through pages
    def add_pagination_controls(self, page_id):
        button_frame = ttk.Frame(self.right_grid)
        button_frame.grid(row=0, column=0, columnspan=2, pady=(0, 8), sticky="w")

        # Previous Page Button
        prev_button = ttk.Button(button_frame, text="Previous page", command=lambda: self.previous_page(page_id))
        prev_button.pack(side=tkinter.LEFT, padx=5)
        prev_button["state"] = "normal" if self.current_page > 0 else "disabled"

        # Page Info Label
        page_label = ttk.Label(button_frame, text=f"Page {self.current_page + 1} of {self.total_pages}")
        page_label.pack(side=tkinter.LEFT, padx=5)

        # Page Entry (for user input)
        page_entry = ttk.Entry(button_frame, width=4)
        page_entry.pack(side=tkinter.LEFT, padx=5)
        page_entry.bind("<Return>", lambda e: self.go_to_page(page_id, page_entry.get()))

        # Go Button (Jump to specific page)
        go_button = ttk.Button(button_frame, text="Go", width=4,
                               command=lambda: self.go_to_page(page_id, page_entry.get()))
        go_button.pack(side=tkinter.LEFT, padx=5)

        # Next Page Button
        next_button = ttk.Button(button_frame, text="Next page", command=lambda: self.next_page(page_id))
        next_button.pack(side=tkinter.LEFT, padx=5)
        next_button["state"] = "normal" if self.current_page < self.total_pages - 1 else "disabled"

    # Goes to the previous page and rebuilds the config page
    def previous_page(self, page_id):
        if self.current_page > 0:
            self.current_page -= 1
            self.update_config_data_on_page()
            self.build_config_data_page(page_id)

    # Goes to a specific page if the input is valid
    def go_to_page(self, page_id, page_num):
        try:
            page_index = int(page_num) - 1  # Convert to 0-based
            if page_index >= 0 and page_index < self.total_pages:
                self.current_page = page_index
                self.update_config_data_on_page()
                self.build_config_data_page(page_id)
            else:
                self.output_current_status('[go_to_page] Skip invalid page number: %s' % page_num)
        except ValueError:
            self.output_current_status('[go_to_page] Skip invalid page number: %s' % page_num)

    # Goes to the next page and rebuilds the config page
    def next_page(self, page_id):
        if self.current_page < self.total_pages - 1:
            self.current_page += 1
            self.update_config_data_on_page()
            self.build_config_data_page(page_id)

    def load_config_data(self, file_name):
        if file_name.endswith('.xml'):
            gen_cfg_data = CGenNCCfgData(file_name)
            if gen_cfg_data.load_xml(file_name) != 0:
                raise Exception(gen_cfg_data.get_last_error())
        else:
            raise Exception('Unsupported file "%s" !' % file_name)
        return gen_cfg_data

    def about(self):
        msg = (
            "Configuration Editor\n--------------------------------\nVersion 0.8\n2020"
        )
        lines = msg.split("\n")
        width = 30
        text = []
        for line in lines:
            text.append(line.center(width, " "))
        messagebox.showinfo("Config Editor", "\n".join(text))

    def update_last_dir(self, path):
        self.last_dir = os.path.dirname(path)

    def get_open_file_name(self, ftype):
        if self.is_config_data_loaded():
            if 'csv' in ftype:
                question = ""
            elif ftype == "vl":
                question = ''
            elif ftype == 'svd':
                question = ''
            elif 'xml' in ftype:
                question = ''
            else:
                raise Exception("Unsupported file type !")
            if question:
                reply = messagebox.askquestion("", question, icon="warning")
                if reply == "no":
                    return None

        file_type = ''
        file_ext = ''
        if 'xml' in ftype:
            file_type += ' XML'
            file_ext += ' xml'
        else:
            file_type = ftype.upper()
            file_ext = ftype

        file_ext = file_ext.split(' ')
        file_ext_opt = ['*.' + i for i in file_ext]
        path = filedialog.askopenfilename(
            initialdir=self.last_dir,
            title="Load file",
            filetypes=(("%s files" % file_type, file_ext_opt), (
                "all files", "*.*")))
        if path:
            self.update_last_dir(path)
            return path
        else:
            return None

    def load_from_delta(self):
        path = self.get_open_file_name("csv")
        if not path:
            return
        elif not path.endswith('.csv'):
            messagebox.showerror("LOADING ERROR", "Unsupported file type %s" % path)
            return
        self.load_delta_file(path)

    def set_variable_runtime(self):
        self.update_config_data_on_page()
        if (not ask_yes_no("Do you want to save the variable to the system?\n")):
            return

        runtime_var_delta_path = "RuntimeVarToWrite.vl"
        bin = b''
        for idx in self.cfg_data_list:
            if self.cfg_data_list[idx].config_type == 'xml':
                bin = self.cfg_data_list[idx].cfg_data_obj.generate_binary_array(True)

        with open(runtime_var_delta_path, "wb") as fd:
            fd.write(bin)

        rc = uefi_var_write.set_variable_from_file(runtime_var_delta_path, abort_when_failure=True)
        if rc == 0:
            err_msg = "Set variable failed."
            messagebox.showinfo("ERROR", err_msg)
            self.output_current_status(err_msg)
            return
        self.load_variable_runtime()
        self.output_current_status("Settings are set to system and save to RuntimeVar.vl")

    def del_all_variable_runtime(self):
        if (not ask_yes_no(f"Do you want to delete all variables in {self.config_xml_path} on system?\n")):
            return

        schema = Schema.load(self.config_xml_path)
        for knob in schema.knobs:
            self.output_current_status(f"Delete variable {knob.name} with namespace {knob.namespace}")
            rc = uefi_var_write.delete_var_by_guid_name(knob.name, knob.namespace)
            if rc == 0:
                self.output_current_status(f"{knob.name} variable was not deleted from system {rc}")
            else:
                self.output_current_status(f"{knob.name} variable is deleted from system")

    def load_delta_file(self, path):
        # assumption is there may be multiple xml files
        # so we can only load this delta file if the file name matches to this xml data
        updated_knobs = 0
        for idx in self.cfg_data_list:
            # if loading xml, ensure that knobs GUID + name exist in any loaded XML
            try:
                config = self.cfg_data_list[idx]
                applied = config.cfg_data_obj.override_default_value(path)
                updated_knobs += applied
                if applied:
                    config.profile_values = {knob: knob.value for knob in config.cfg_data_obj.schema.knobs}
            except Exception as e:
                messagebox.showerror("LOADING ERROR", str(e))
                return

        if path.endswith('.csv'):
            if updated_knobs == 0:
                messagebox.showerror('CSV Loading Error', 'Loaded CSV did not apply to any loaded config file!')
                return
        else:
            raise Exception('Unsupported file "%s" !' % path)

        self.update_last_dir(path)
        self.refresh_config_data_page()

    def load_from_raw_bin(self):
        path = self.get_open_file_name("vl")
        if not path:
            return
        self.load_bin_file(path, False)

    def load_from_bin(self):
        path = self.get_open_file_name("vl")
        if not path:
            return
        self.load_bin_file(path)

    def load_from_svd(self):
        path = self.get_open_file_name("svd")
        if not path:
            return
        for idx in self.cfg_data_list:
            self.cfg_data_list[idx].cfg_data_obj.load_from_svd(path)
            self.refresh_config_data_page()

    def iter_config_differences(self, compare_to_profile=False):
        for config in self.cfg_data_list.values():
            schema = config.cfg_data_obj.schema
            for knob in schema.knobs:
                reference = config.profile_values.get(knob) if compare_to_profile else None
                for path, old, new in knob.iter_leaf_differences(reference):
                    yield os.path.basename(schema.path), knob.namespace, path, old, new

    def show_xml_default_differences(self):
        self.update_config_data_on_page()
        dialog = tkinter.Toplevel(self.master)
        dialog.title("XML Default Differences")
        dialog.transient(self.master)
        dialog.columnconfigure(0, weight=1)
        dialog.rowconfigure(1, weight=1)

        columns = ("Source XML", "Namespace", "Config item", "XML default", "Current value")
        table = ttk.Treeview(dialog, columns=columns, show="headings", height=12)
        for column, width in zip(columns, (150, 275, 300, 120, 120)):
            table.heading(column, text=column)
            table.column(column, width=width, anchor="w")
        table.grid(row=1, column=0, sticky="nsew")
        vertical = ttk.Scrollbar(dialog, orient="vertical", command=table.yview)
        vertical.grid(row=1, column=1, sticky="ns")
        horizontal = ttk.Scrollbar(dialog, orient="horizontal", command=table.xview)
        horizontal.grid(row=2, column=0, sticky="ew")
        table.configure(yscrollcommand=vertical.set, xscrollcommand=horizontal.set)

        count = 0
        for row in self.iter_config_differences():
            table.insert("", "end", values=row)
            count += 1
        summary = f"Items differing from XML defaults: {count}" if count else "All items match their XML defaults."
        ttk.Label(dialog, text=summary).grid(row=0, column=0, sticky="w", padx=8, pady=8)
        ttk.Button(dialog, text="Close", command=dialog.destroy).grid(row=3, column=0, pady=8)
        dialog.bind("<Escape>", lambda event: dialog.destroy())
        dialog.wait_visibility()
        dialog.grab_set()
        table.focus_set()

    def print_diff_cfg(self):
        # Preserve the binary load report's profile baseline, separate from the XML-only view.
        found = False
        for source, namespace, path, old, new in self.iter_config_differences(compare_to_profile=True):
            message = f"Modified {source}: {namespace}.{path} from {old} to {new}"
            print(message)
            self.output_current_status(message)
            found = True
        if not found:
            message = "No modified knobs relative to the loaded profile or XML defaults."
            print(message)
            self.output_current_status(message)

    def load_bin_file(self, path, print_diff=True):
        with open(path, "rb") as fd:
            bin_data = bytearray(fd.read())

        try:
            for idx in self.cfg_data_list:
                self.reload_config_data_from_bin(bin_data, idx, True)
        except Exception as e:
            messagebox.showerror("LOADING ERROR", str(e))
            return
        self.output_current_status(f"{path} file is loaded\n")
        print("\n", f"{path} file is loaded\n")
        if print_diff:
            self.print_diff_cfg()
        print()

    def load_cfg_file(self, path, file_id, clear_config):
        # Clear out old config if requested
        if clear_config is True:
            self.clear_search()
            self.clear_widgets_inLayout()
            self.left.delete(*self.left.get_children())
            self.left.column("#0", minwidth=20)
            self.page_list.clear()
            self.page_cfg_map.clear()
            self.page_id = ""
            self.cfg_data_list = {}

        self.cfg_data_list[file_id] = cfg_data()

        # Set up the config type to begin with
        if path.lower().endswith('.xml'):
            self.cfg_data_list[file_id].config_type = 'xml'
        else:
            raise Exception("Unsupported file format")

        self.cfg_data_list[file_id].cfg_data_obj = self.load_config_data(path)

        self.update_last_dir(path)
        self.cfg_data_list[file_id].org_cfg_data_bin = self.cfg_data_list[file_id].cfg_data_obj.generate_binary_array(
            False
        )
        self.build_config_page_tree(self.cfg_data_list[file_id].cfg_data_obj.get_cfg_page()["root"], "", file_id)
        if not self.left.selection():
            first = next((page for page, items in self.page_list.items() if items), None)
            if first is not None:
                self.left.selection_set(first)
                self.left.focus(first)
                self.left.see(first)

        for menu in self.menu_string:
            self.file_menu.entryconfig(menu, state="normal")

        if self.admin_mode:
            for menu in self.variable_menu_string:
                self.variable_menu.entryconfig(menu, state="normal")

        self.config_xml_path = path
        self.output_current_status(f"{path} file is loaded")
        # load xml file and get the hash value of all xml nodes
        config_xml_hash = get_xml_full_hash(self.config_xml_path)

        # Compare the xml hash and the hash claimed in FW.
        if self.bios_schema_xml_hash is not None and config_xml_hash != self.bios_schema_xml_hash:
            self.output_current_status("WARNING: Config xml file hash mismatches with system FW", color="red")
            self.output_current_status(f"FW ConfigXml Hash = {self.bios_schema_xml_hash}", color="red")
            self.output_current_status(f"{self.config_xml_path} Hash  = {config_xml_hash}", color="red")
            print("WARNING: Config xml file hash mismatches with system FW")
            print(f"FW ConfigXml Hash = {self.bios_schema_xml_hash}")
            print(f"{self.config_xml_path} Hash  = {config_xml_hash}")
            return 1

        return 0

    def load_from_ml_and_clear(self):
        path = self.get_open_file_name('xml')
        if not path:
            return

        # we are opening a new file and clearing out the other ones, start at 0
        file_id = 0

        self.load_cfg_file(path, file_id, True)

    def load_from_ml(self):
        path = self.get_open_file_name('xml')
        if not path:
            return

        # we are opening a new file, so increment the file_id
        file_id = len(self.cfg_data_list)

        self.load_cfg_file(path, file_id, False)

    def load_variable_runtime(self):
        status = uefi_var_read.read_all_uefi_vars("RuntimeVar.vl", self.config_xml_path)
        info_msg = "Settings are read from system and save to RuntimeVar.vl"
        if status == -1:
            info_msg = f"No Config Var is found, all the data from from {self.config_xml_path}"
            messagebox.showinfo("WARNING", f"No Config Var is found, all the data from from {self.config_xml_path}")
        else:
            self.load_bin_file("RuntimeVar.vl")

        self.output_current_status(info_msg)

    def get_save_file_name(self, extension):
        file_ext = extension.split(' ')
        file_ext_opt = ['*.' + i for i in file_ext]
        path = filedialog.asksaveasfilename(
            initialdir=self.last_dir,
            title="Save file",
            defaultextension=extension,
            filetypes=(("%s files" % extension, file_ext_opt), ("All Files", "*.*")))
        if path:
            self.last_dir = os.path.dirname(path)
            return path
        else:
            return None

    def save_delta_file(self, full=False):
        path = self.get_save_file_name("csv")
        if not path:
            return

        # assumption is there may be multiple xml file
        # xml changes get saved to csv
        for file_id in self.cfg_data_list:
            self.update_config_data_on_page()

            # replace .dlt with .csv and append unique filename identifier
            csv_path = path[:-4] + self.cfg_data_list[file_id].cfg_data_obj._cur_page + ".csv"

            new_data = self.cfg_data_list[file_id].cfg_data_obj.generate_binary_array(False)
            self.cfg_data_list[file_id].cfg_data_obj.generate_delta_file_from_bin(
                csv_path, self.cfg_data_list[file_id].org_cfg_data_bin, new_data, full
            )

    def create_settings_xml(self, filename, version, lsv, settingslist):

        with open(filename, "w") as f:
            f.write('<?xml version="1.0" encoding="utf-8"?>\n')
            f.write('<SettingsPacket xmlns="urn:UefiSettings-Schema">\n')
            f.write('    <CreatedBy>Dfci Testcase Libraries</CreatedBy>\n')
            f.write('    <CreatedOn>')

            print(datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), end='', file=f)

            f.write('</CreatedOn>\n')
            f.write('    <Version>')
            print(version, end='', file=f)
            f.write('</Version>\n')
            f.write('    <LowestSupportedVersion>')
            print(lsv, end='', file=f)
            f.write('</LowestSupportedVersion>\n')
            f.write('    <Settings>\n')

            #
            # The settings list is a list of a list.  The lowest level list is really a tuple of
            # setting id and value
            #
            for setting in settingslist:
                f.write('        <Setting>\n')
                f.write('            <Id>')
                print(setting[0], end='', file=f)
                f.write('</Id>\n')
                f.write('            <Value>')
                print(setting[1], end='', file=f)
                f.write('</Value>\n')
                f.write('        </Setting>\n')

            f.write('    </Settings>\n')
            f.write('</SettingsPacket>\n')

        return True

    def save_to_svd(self, full):
        path = self.get_save_file_name("svd")
        if not path:
            return

        base64_path = path
        temp_file = path + ".tmp"
        settings = []

        self.update_config_data_on_page()
        for idx in self.cfg_data_list:
            if full:
                index = 0
                uefi_var, name = self.cfg_data_list[idx].cfg_data_obj.get_var_by_index(index)
                while uefi_var is not None:
                    b64data = base64.b64encode(uefi_var)
                    settings.append(
                        (name, b64data.decode("utf-8"))
                    )
                    index += 1
                    uefi_var, name = self.cfg_data_list[idx].cfg_data_obj.get_var_by_index(index)
            else:
                # only put changed settings in svd
                new_data = self.cfg_data_list[idx].cfg_data_obj.generate_binary_array(False)
                (name_array, var_array) = self.cfg_data_list[idx].cfg_data_obj.generate_delta_svd_from_bin(
                    self.cfg_data_list[idx].org_cfg_data_bin, new_data
                )

                for index in range(len(name_array)):
                    b64data = base64.b64encode(var_array[index])
                    settings.append(
                        (name_array[index], b64data.decode("utf-8"))
                    )

        self.create_settings_xml(
            filename=temp_file, version=1, lsv=1, settingslist=settings
        )

        # To remove the line ends and spaces
        with open(temp_file, "r") as tf:
            with open(base64_path, "w") as ff:
                for line in tf:
                    line = line.strip().rstrip("\n")
                    ff.write(line)
        os.remove(temp_file)

    def save_to_delta(self):
        self.save_delta_file()

    def save_full_to_delta(self):
        self.save_delta_file(True)

    def save_delta_to_bin(self):
        # XML only function to save the changed values to a binary
        path = self.get_save_file_name("vl")
        if not path:
            return

        self.update_config_data_on_page()

        bin = b''
        for idx in self.cfg_data_list:
            if self.cfg_data_list[idx].config_type == 'xml':
                bin += self.cfg_data_list[idx].cfg_data_obj.generate_delta_binary_array()

        with open(path, "wb") as fd:
            fd.write(bin)

    def save_to_bin(self):
        path = self.get_save_file_name("vl")
        if not path:
            return

        self.update_config_data_on_page()
        with open(path, "wb") as fd:
            bins = b''
            for idx in self.cfg_data_list:
                bin = self.cfg_data_list[idx].cfg_data_obj.generate_binary_array(True)

                bins += bin

            fd.write(bins)

    def save_full_to_svd(self):
        self.save_to_svd(True)

    def save_delta_to_svd(self):
        self.save_to_svd(False)

    def refresh_config_data_page(self):
        self.clear_widgets_inLayout()
        self.on_config_page_select_change(None)

    def reload_config_data_from_bin(self, bin_dat, file_id, is_variable_list_format):
        self.cfg_data_list[file_id].cfg_data_obj.load_default_from_bin(bin_dat, is_variable_list_format)
        self.refresh_config_data_page()

    def set_config_item_value(self, item, value_str, file_id):
        itype = item["type"].split(",")[0]
        if itype == "Table":
            new_value = value_str
        elif itype == "EditText":
            length = (self.cfg_data_list[file_id].cfg_data_obj.get_cfg_item_length(item) + 7) // 8
            new_value = value_str[:length]
            if item["value"].startswith("'"):
                new_value = "'%s'" % new_value
        elif itype.upper() in ['FLOAT_KNOB', 'INTEGER_KNOB', 'ENUM_KNOB', 'BOOL_KNOB']:
            try:
                self.cfg_data_list[file_id].cfg_data_obj.set_item_value(value_str, item)
                new_value = self.cfg_data_list[file_id].cfg_data_obj.reformat_value_str(
                    value_str, self.cfg_data_list[file_id].cfg_data_obj.get_cfg_item_length(item), item=item
                )
            except Exception:
                print("WARNING: Failed to format knob value string '%s' for '%s' !" % (value_str, item['path']))
                new_value = item['value']
        else:
            try:
                new_value = self.cfg_data_list[file_id].cfg_data_obj.reformat_value_str(
                    value_str,
                    self.cfg_data_list[file_id].cfg_data_obj.get_cfg_item_length(item),
                    item["value"],
                )
            except Exception:
                print(
                    "WARNING: Failed to format value string '%s' for '%s' !"
                    % (value_str, item["path"])
                )
                new_value = item["value"]

        if item["value"] != new_value:
            if self.debug:
                print(
                    "Update %s from %s to %s !"
                    % (item["cname"], item["value"], new_value)
                )
                self.output_current_status("Update %s from %s to %s !" % (item["cname"], item["value"], new_value))
            item["value"] = new_value

    def get_config_data_item_from_widget(self, widget, label=False):
        name, file_id = self.get_object_name(widget)
        if not name or not len(self.page_list):
            return None

        if name.startswith("LABEL_"):
            if label:
                path = name[6:]
            else:
                return None
        else:
            path = name

        item = self.cfg_data_list[file_id].cfg_data_obj.get_item_by_path(path)
        return item

    def update_config_data_from_widget(self, widget, args):
        item = self.get_config_data_item_from_widget(widget)
        if item is None:
            return
        elif not item:
            if isinstance(widget, ttk.Label):
                return
            raise Exception('Failed to find "%s" !' % self.get_object_name(widget)[0])

        file_id = self.get_object_name(widget)[1]

        itype = item["type"].split(",")[0]
        if itype == "Combo":
            opt_list = self.cfg_data_list[file_id].cfg_data_obj.get_cfg_item_options(item)
            tmp_list = [opt[0] for opt in opt_list]
            idx = widget.current()
            self.set_config_item_value(item, tmp_list[idx], file_id)
        elif itype in ["EditNum", "EditText"]:
            self.set_config_item_value(item, widget.get(), file_id)
        elif itype in ["Table"]:
            new_value = bytes_to_bracket_str(widget.get())
            self.set_config_item_value(item, new_value, file_id)
        elif itype.upper() in ['ENUM_KNOB', 'BOOL_KNOB']:
            opt_list = self.cfg_data_list[file_id].cfg_data_obj.get_cfg_item_options(item)
            tmp_list = [opt for opt in opt_list]
            idx = widget.current()
            self.set_config_item_value(item, tmp_list[idx], file_id)
        elif itype.upper() in ['FLOAT_KNOB', 'INTEGER_KNOB']:
            self.set_config_item_value(item, widget.get(), file_id)

    def evaluate_condition(self, item, file_id):
        try:
            result = self.cfg_data_list[file_id].cfg_data_obj.evaluate_condition(item)
        except Exception:
            print(
                "WARNING: Condition '%s' is invalid for '%s' !"
                % (item["condition"], item["path"])
            )
            result = 1
        return result

    @staticmethod
    def setting_caption(item):
        caption = item["name"]
        if item["cname"].endswith("]") and not caption.endswith("]"):
            caption += " [" + item["cname"].rsplit("[", 1)[-1]
        return caption

    def add_config_item(self, item, row, file_id):
        parent = self.right_grid
        name = ttk.Label(parent, text=self.setting_caption(item), anchor="w", style="Setting.TLabel")

        parts = item["type"].split(",")
        itype = parts[0]
        widget = None

        if itype == "Combo":
            # Build
            opt_list = self.cfg_data_list[file_id].cfg_data_obj.get_cfg_item_options(item)
            current_value = self.cfg_data_list[file_id].cfg_data_obj.get_cfg_item_value(item, False)
            option_list = []
            current = None

            for idx, option in enumerate(opt_list):
                option_str = option[0]
                try:
                    option_value = self.cfg_data_list[file_id].cfg_data_obj.get_value(
                        option_str, len(option_str), False
                    )
                except Exception:
                    option_value = 0
                    print(
                        'WARNING: Option "%s" has invalid format for "%s" !'
                        % (option_str, item["path"])
                    )
                if option_value == current_value:
                    current = idx
                option_list.append(option[1])

            widget = ttk.Combobox(parent, value=option_list, state="readonly")
            widget.bind("<<ComboboxSelected>>", self.combo_select_changed)
            widget.unbind_class("TCombobox", "<MouseWheel>")

            if current is None:
                print(
                    'WARNING: Value "%s" is an invalid option for "%s" !'
                    % (current_value, item["path"])
                )
            else:
                widget.current(current)

        elif itype == "EditText":
            txt_val = tkinter.StringVar()
            widget = ttk.Entry(parent, textvariable=txt_val)
            txt_val.trace(
                "w",
                lambda *args: self.limit_entry_size(
                    txt_val, (self.cfg_data_list[file_id].cfg_data_obj.get_cfg_item_length(item) + 7) // 8
                ),
            )
            txt_val.set(item["value"].strip("'"))

        elif itype in ["Table"]:
            bins = self.cfg_data_list[file_id].cfg_data_obj.get_cfg_item_value(item, True)
            col_hdr = item["option"].split(",")
            widget = custom_table(parent, col_hdr, bins)

        elif itype.upper() in ['EDITNUM', 'FLOAT_KNOB', 'INTEGER_KNOB']:
            widget = ttk.Entry(parent)
            value = item['value'].strip("{").strip("}").strip()
            widget.insert(0, value)
            widget.bind("<FocusOut>", self.edit_num_finished)

        elif itype.upper() in ['STRUCT_KNOB']:
            # These are only displayed as labels and show helper tags
            create_tool_tip(name, item['help'])
            self.set_object_name(name, 'LABEL_' + item['path'], file_id)
            name.configure(style="Section.TLabel")
            name.grid(row=row, column=0, columnspan=2, pady=(12, 4), sticky="ew")

        elif itype.upper() in ['ARRAY_KNOB']:
            # Do nothing, as the array members is flattened and come next
            widget = None

        elif itype.upper() in ['ENUM_KNOB', 'BOOL_KNOB']:
            # Build
            opt_list = self.cfg_data_list[file_id].cfg_data_obj.get_cfg_item_options(item)
            current_value = self.cfg_data_list[file_id].cfg_data_obj.get_cfg_item_value(item, False)
            option_list = []
            current = None

            for idx, option in enumerate(opt_list):
                option_str = option
                try:
                    option_value = self.cfg_data_list[file_id].cfg_data_obj.get_value(
                        item, len(option_str), False, option_str
                    )
                except Exception:
                    option_value = 0
                    print('WARNING: Option "%s" has invalid format for "%s" !' % (option_str, item['path']))
                if option_value == current_value:
                    current = idx
                option_list.append(option)

            widget = ttk.Combobox(parent, value=option_list, state="readonly")
            widget.bind("<<ComboboxSelected>>", self.combo_select_changed)
            widget.unbind_class("TCombobox", "<MouseWheel>")

            if current is None:
                print('WARNING: Value "%s" is an invalid option for "%s" !' %
                      (current_value, item['path']))
            else:
                widget.current(current)

        else:
            if itype and itype not in ["Reserved"]:
                print(
                    "WARNING: Type '%s' is invalid for '%s' !" % (itype, item["path"])
                )

        if widget:
            self.field_widgets[name] = widget
            create_tool_tip(widget, item["help"])
            self.set_object_name(name, "LABEL_" + item["path"], file_id)
            self.set_object_name(widget, item["path"], file_id)
            name.configure(wraplength=max(1, self.conf_canvas.winfo_width() * 2 // 5 - 12))
            name.grid(row=row, column=0, padx=(0, 12), pady=4, sticky="ew")
            if isinstance(widget, custom_table):
                widget.grid(row=row + 1, column=0, columnspan=2, sticky="ew")
            else:
                widget.grid(row=row, column=1, pady=4, sticky="ew")

    def update_config_data_on_page(self):
        self.walk_widgets_in_layout(
            self.right_grid, self.update_config_data_from_widget
        )

    def output_current_status(self, output_log, color=INK):
        unique_tag = f"color_{color}"
        # Configure the color tag only if it hasn't been set before
        if unique_tag not in self.status.tag_names():
            self.status.tag_config(unique_tag, foreground=color)

        # Insert the log with the unique color tag
        self.status.configure(state="normal")
        self.status.insert(tkinter.END, output_log + "\n", (unique_tag,))
        self.status.configure(state="disabled")
        self.status.see(tkinter.END)  # Auto-scroll to the bottom


if __name__ == "__main__":
    root = tkinter.Tk()
    app = application(master=root)
    root.title("Config Editor")
    root.mainloop()
