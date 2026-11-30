# Window of a single task, the note editor and their dialogs

import tkinter as tk
from tkinter import messagebox, filedialog
import os
import re
import shutil
from datetime import date

from database import (
    get_task, get_checkpoints, set_iteration_count,
    task_status, checkpoint_state, next_checkpoint_state, set_checkpoint_state,
    in_progress_count, STATE_TODO, STATE_DOING, STATE_DONE,
    get_notes, create_note, update_note,
    get_links, create_link, update_link, delete_link,
    update_task,
    add_checkpoint, delete_checkpoint, update_checkpoint, move_checkpoint,
    get_attachments, create_attachment, soft_delete_attachment, restore_attachment,
    get_attachment_dir, resolve_attachment_path, unique_path, duplicate_task,
    checkpoint_progress, can_delete_checkpoint, extend_task_due_date,
    get_dependencies, set_dependencies, predecessors, blockers, can_be_predecessor,
    dependency_error, earliest_start, apply_dependent_dates,
)
from reminders import read_reminder_field, reminder_text, REMINDER_HINT
from ui_helpers import (
    COLORS, FONT_HEADING, FONT_BODY, FONT_SMALL, font, mono_font,
    Dialog, make_button, make_icon_button, bind_hover, make_tooltip,
    make_scroll_area, widget_alive, open_path, grab_when_visible,
    remember_geometry, parse_date_range, due_text, due_color, start_text, DATE_HINT,
    progress_text, start_color,
    enable_file_drop, drop_available,
)

FONT_TITLE = font(16, "bold")

HIGHLIGHT_COLORS = [
    ("#FFD700", "Yellow"),
    ("#FF6B6B", "Red"),
    ("#90EE90", "Green"),
    ("#87CEEB", "Blue"),
    ("#DDA0DD", "Purple"),
    ("#FFA500", "Orange"),
]

CHECKPOINT_TYPES = [("check", "Checkbox"), ("counter", "Counter (+/−)")]
CHECKPOINT_STATE_CHOICES = [(STATE_TODO, "Not started"), (STATE_DOING, "In progress"),
                            (STATE_DONE, "Done")]


def _row_bg(checkpoint: dict) -> str:
    """Background of a checkpoint row: done, in progress or not started
    (a counter is done once it was used)."""
    if checkpoint.get("checkpoint_type") == "counter":
        return COLORS["checkpoint_done"] if checkpoint.get("iteration_count", 0) > 0 \
            else COLORS["checkpoint_undone"]
    return {STATE_DONE: COLORS["checkpoint_done"], STATE_DOING: COLORS["checkpoint_doing"],
            STATE_TODO: COLORS["checkpoint_undone"]}[checkpoint_state(checkpoint)]

# Main task window

class TaskWindow:
    def __init__(self, parent, task_id: int, on_close=None, open_task=None):
        self.task_id  = task_id
        self.on_close = on_close
        self.open_task = open_task   # function(task_id) opening another task (duplicate)
        self.task     = get_task(task_id)
        if not self.task:
            messagebox.showerror("Error", f"Task #{task_id} does not exist.", parent=parent)
            return

        self.window = tk.Toplevel(parent)
        self.window.title(self.task["title"])
        self.window.configure(bg=COLORS["bg"])
        self.window.minsize(800, 500)
        remember_geometry(self.window, "task", "1100x700", size_only=True)

        self.window.protocol("WM_DELETE_WINDOW", self.close)

        self._open_note_windows = {}
        self._checkpoints_canvas = None  # reference to kanban canvas
        self._build_ui()
        self._load_all()

    # Building layout

    def _build_ui(self):
        header = tk.Frame(self.window, bg=COLORS["panel"])
        header.pack(fill="x")

        self.title_label = tk.Label(
            header, text=self.task["title"],
            font=FONT_TITLE, bg=COLORS["panel"],
            fg=COLORS["accent"], padx=20, pady=12
        )
        self.title_label.pack(side="left")

        self.desc_label = tk.Label(
            header,
            text=self.task.get("description") or "",
            font=FONT_BODY, bg=COLORS["panel"],
            fg=COLORS["text_dim"], padx=4, pady=12
        )
        if self.task.get("description"):
            self.desc_label.pack(side="left")

        self.edit_btn = make_icon_button(header, "✏", self._edit_task_info,
                                         bg=COLORS["panel"], font=FONT_BODY, padx=10)
        self.edit_btn.pack(side="left", padx=(4, 0))

        make_button(header, "Duplicate", self._duplicate, kind="secondary",
                    small=True).pack(side="right", padx=12)
        self.due_label = tk.Label(header, text="", font=font(9, "bold"),
                                  bg=COLORS["panel"], fg=COLORS["text_dim"], padx=8)
        self.due_label.pack(side="right")
        self.start_label = tk.Label(header, text="", font=FONT_SMALL,
                                    bg=COLORS["panel"], fg=COLORS["text_dim"], padx=4)
        self.start_label.pack(side="right")
        self.remind_label = tk.Label(header, text="", font=FONT_SMALL,
                                     bg=COLORS["panel"], fg=COLORS["accent2"], padx=4)
        self.remind_label.pack(side="right")

        tk.Frame(self.window, bg=COLORS["accent"], height=2).pack(fill="x")

        main = tk.Frame(self.window, bg=COLORS["bg"])
        main.pack(fill="both", expand=True)
        main.rowconfigure(0, weight=1)
        main.rowconfigure(1, weight=0)
        main.columnconfigure(0, weight=3)
        main.columnconfigure(1, weight=2)

        self.kanban_frame = tk.Frame(main, bg=COLORS["bg"])
        self.kanban_frame.grid(row=0, column=0, sticky="nsew", padx=(12, 6), pady=12)
        self._build_kanban_panel(self.kanban_frame)

        self.notes_frame = tk.Frame(main, bg=COLORS["bg"])
        self.notes_frame.grid(row=0, column=1, sticky="nsew", padx=(6, 12), pady=12)
        self._build_notes_panel(self.notes_frame)

        bottom = tk.Frame(main, bg=COLORS["bg"])
        bottom.grid(row=1, column=0, columnspan=2, sticky="ew", padx=12, pady=(0, 12))
        bottom.columnconfigure(0, weight=3)
        bottom.columnconfigure(1, weight=2)

        self.links_frame = tk.Frame(bottom, bg=COLORS["bg"])
        self.links_frame.grid(row=0, column=0, sticky="new", padx=(0, 6))
        self._build_links_panel(self.links_frame)

        self.attachments_frame = tk.Frame(bottom, bg=COLORS["bg"])
        self.attachments_frame.grid(row=0, column=1, sticky="new", padx=(6, 0))
        self._build_attachments_panel(self.attachments_frame)

    # Panel: Kanban

    def _build_kanban_panel(self, parent):
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)

        hdr = tk.Frame(parent, bg=COLORS["panel"])
        hdr.grid(row=0, column=0, sticky="ew")
        tk.Label(hdr, text="CHECKPOINTS", font=FONT_HEADING,
                 bg=COLORS["panel"], fg=COLORS["accent"],
                 padx=12, pady=8).pack(side="left")
        self.progress_label = tk.Label(
            hdr, text="", font=FONT_SMALL,
            bg=COLORS["panel"], fg=COLORS["text_dim"], padx=12
        )
        self.progress_label.pack(side="right")

        container, canvas, self.checkpoints_inner = make_scroll_area(parent)
        container.grid(row=1, column=0, sticky="nsew", pady=(4, 0))
        self._checkpoints_canvas = canvas

    def _load_kanban(self):
        for w in self.checkpoints_inner.winfo_children():
            w.destroy()

        checkpoints = get_checkpoints(self.task_id)
        self._checkpoints = checkpoints
        self._deps = get_dependencies(self.task_id)
        done, total = checkpoint_progress(checkpoints)
        self._finished = total > 0 and done == total
        self._update_due_label()

        self._checkpoint_vars = {}

        if not checkpoints:
            tk.Label(
                self.checkpoints_inner,
                text="Kanban is empty.\nAdd first checkpoint below.",
                font=FONT_SMALL, bg=COLORS["bg"], fg=COLORS["text_dim"],
                pady=16, justify="center"
            ).pack()
        else:
            for checkpoint in checkpoints:
                bg = _row_bg(checkpoint)
                row = tk.Frame(self.checkpoints_inner, bg=bg, pady=6, padx=10)
                row.pack(fill="x", pady=2)

                if checkpoint.get("checkpoint_type", "check") == "counter":
                    self._make_counter_row(row, checkpoint, checkpoints)
                else:
                    self._make_check_row(row, checkpoint, checkpoints)

        add_frame = tk.Frame(self.checkpoints_inner, bg=COLORS["bg"], pady=4)
        add_frame.pack(fill="x", pady=(6, 0))
        make_button(add_frame, "+ Add Checkpoint", self._add_checkpoint,
                    kind="secondary", small=True).pack(side="left", padx=10)

    def _make_check_row(self, row: tk.Frame, checkpoint: dict, checkpoints: list):
        state = checkpoint_state(checkpoint)
        bg = _row_bg(checkpoint)

        # Three states: the "indeterminate" look of the checkbox means in progress
        var = tk.StringVar(value=state)
        self._checkpoint_vars[checkpoint["id"]] = var

        cb = tk.Checkbutton(
            row, variable=var, onvalue=STATE_DONE, offvalue=STATE_TODO,
            tristatevalue=STATE_DOING,
            bg=bg, activebackground=COLORS["card_hover"],
            selectcolor=COLORS["check_on"], fg=COLORS["text"],
            command=lambda sid=checkpoint["id"], s=state: self._cycle_checkpoint(sid, s)
        )
        cb.pack(side="left")
        waiting = blockers(checkpoint, checkpoints, self._deps)
        if waiting and state == STATE_TODO:
            # Can't start while a checkpoint it depends on isn't completed
            cb.config(state="disabled")
            make_tooltip(cb, "Waiting for: " + ", ".join(c["name"] for c in waiting))
        else:
            make_tooltip(cb, "Click: not started → in progress → done")

        tk.Label(
            row, text=checkpoint["name"], font=FONT_BODY, bg=bg,
            fg=COLORS["text_dim"] if state == STATE_TODO else COLORS["text"]
        ).pack(side="left", padx=(4, 0))
        if state == STATE_DOING:
            tk.Label(row, text="in progress", font=font(8, "italic"), bg=bg,
                     fg=COLORS["accent2"]).pack(side="left", padx=(8, 0))
        dep_text, dep_color = _dependency_text(checkpoint, checkpoints, self._deps, state)
        if dep_text:
            tk.Label(row, text=dep_text, font=FONT_SMALL, bg=bg,
                     fg=dep_color).pack(side="left", padx=(8, 0))

        self._pack_checkpoint_controls(row, checkpoint, checkpoints, bg)

    def _make_counter_row(self, row: tk.Frame, checkpoint: dict, checkpoints: list):
        count = checkpoint.get("iteration_count", 0)
        is_done = count > 0
        bg = _row_bg(checkpoint)

        minus = tk.Label(
            row, text=" − ", font=FONT_BODY,
            bg=COLORS["btn_secondary"], fg=COLORS["text"],
            cursor="hand2", relief="flat", padx=4
        )
        minus.pack(side="left")

        count_lbl = tk.Label(
            row, text=f"× {count}", font=mono_font(10, "bold"),
            bg=bg, fg=COLORS["accent2"] if is_done else COLORS["text_dim"],
            width=5, anchor="center"
        )
        count_lbl.pack(side="left", padx=2)

        plus = tk.Label(
            row, text=" + ", font=FONT_BODY,
            bg=COLORS["btn"], fg="white",
            cursor="hand2", relief="flat", padx=4
        )
        plus.pack(side="left")

        tk.Label(
            row, text=f"  {checkpoint['name']}  (optional, repeatable)",
            font=FONT_BODY, bg=bg,
            fg=COLORS["text"] if is_done else COLORS["text_dim"]
        ).pack(side="left", padx=(6, 0))

        self._pack_checkpoint_controls(row, checkpoint, checkpoints, bg)

        def change(delta, sid=checkpoint["id"]):
            current_checkpoints = get_checkpoints(self.task_id)
            current = next((s["iteration_count"] for s in current_checkpoints if s["id"] == sid), 0)
            set_iteration_count(sid, max(0, current + delta))
            self._reload_kanban_keep_scroll()
            if current > 0 and current + delta <= 0:
                self._extend_task_due_for(sid)

        minus.bind("<Button-1>", lambda e: change(-1))
        plus.bind("<Button-1>",  lambda e: change(+1))
        minus.bind("<Enter>", lambda e: minus.config(bg=COLORS["card_hover"]))
        minus.bind("<Leave>", lambda e: minus.config(bg=COLORS["btn_secondary"]))
        plus.bind("<Enter>",  lambda e: plus.config(bg=COLORS["btn_hover"]))
        plus.bind("<Leave>",  lambda e: plus.config(bg=COLORS["btn"]))

    def _pack_checkpoint_controls(self, row: tk.Frame, checkpoint: dict, checkpoints: list, bg: str):
        """Adds control buttons (up/down/edit) to the right side of the checkpoint row.
        The final checkpoint has no arrows: it always stays at the end of the list."""
        order = checkpoint["checkpoint_order"]
        movable = [c["checkpoint_order"] for c in checkpoints if not c.get("is_final")]
        is_final = bool(checkpoint.get("is_final"))

        ctrl = tk.Frame(row, bg=bg)
        ctrl.pack(side="right")

        # When it was completed (a counter: when it was used the last time)
        if checkpoint.get("completed_at") and checkpoint["completed"]:
            prefix = "last " if checkpoint.get("checkpoint_type") == "counter" else ""
            tk.Label(row, text=prefix + checkpoint["completed_at"][:10], font=FONT_SMALL,
                     bg=bg, fg=COLORS["text_dim"]).pack(side="right", padx=(0, 8))
        # When work on it started
        elif checkpoint.get("in_progress") and checkpoint.get("started_at"):
            tk.Label(row, text="started " + checkpoint["started_at"][:10], font=FONT_SMALL,
                     bg=bg, fg=COLORS["text_dim"]).pack(side="right", padx=(0, 8))

        # Planned dates, only while the checkpoint is not completed
        done = bool(checkpoint["completed"])
        due = checkpoint.get("due_date")
        if due and not done:
            tk.Label(row, text=due_text(due, done), font=font(8, "bold"),
                     bg=bg, fg=due_color(due, done)).pack(side="right", padx=(0, 8))
        start = start_text(checkpoint.get("start_date"), done)
        if start:
            started = done or bool(checkpoint.get("in_progress"))
            tk.Label(row, text=start, font=FONT_SMALL, bg=bg,
                     fg=start_color(checkpoint.get("start_date"), started)
                     ).pack(side="right", padx=(0, 8))
        remind = _pending_reminder_text(checkpoint)
        if remind and not done:
            tk.Label(row, text=remind, font=FONT_SMALL,
                     bg=bg, fg=COLORS["accent2"]).pack(side="right", padx=(0, 8))

        make_icon_button(
            ctrl, "✏",
            lambda s=dict(checkpoint): self._edit_checkpoint(s, checkpoints),
            bg=bg
        ).pack(side="right")

        # Arrows: an arrow which can not be used is invisible (text in background color)
        arrow_font = font(7)
        for symbol, direction, enabled in (
                ("▼", "down", not is_final and order < max(movable, default=0)),
                ("▲", "up",   not is_final and order > min(movable, default=0))):
            if enabled:
                make_icon_button(
                    ctrl, symbol,
                    lambda sid=checkpoint["id"], d=direction: self._move_checkpoint(sid, d),
                    bg=bg, font=arrow_font, padx=2
                ).pack(side="right")
            else:
                tk.Label(ctrl, text=symbol, font=arrow_font, bg=bg, fg=bg,
                         padx=2).pack(side="right")

    # Kanban actions

    def _reload_kanban_keep_scroll(self):
        """Reloads the kanban board while keeping the scroll position."""
        yview = self._checkpoints_canvas.yview() if self._checkpoints_canvas else (0.0, 1.0)
        self._load_kanban()
        if self._checkpoints_canvas and yview[0] > 0:
            self._checkpoints_canvas.after(10,
                lambda y=yview[0]: self._checkpoints_canvas.yview_moveto(y))

    def _cycle_checkpoint(self, checkpoint_id: int, old_state: str):
        """A click on the checkbox: not started -> in progress -> done -> not started.
        A checkpoint can't move on while a checkpoint it depends on isn't completed."""
        new_state = next_checkpoint_state(old_state)
        checkpoint = next((c for c in self._checkpoints if c["id"] == checkpoint_id), None)
        waiting = blockers(checkpoint, self._checkpoints, self._deps) if checkpoint else []
        if new_state != STATE_TODO and waiting:
            self._reload_kanban_keep_scroll()   # puts the checkbox back as it was
            messagebox.showinfo(
                "Waiting for Other Checkpoints",
                f"\"{checkpoint['name']}\" can't be started or completed before:\n\n"
                + "\n".join(f"  • {c['name']}" for c in waiting)
                + "\n\nYou can set it back to \"not started\" with ✏.",
                parent=self.window)
            return
        set_checkpoint_state(checkpoint_id, new_state)
        self._reload_kanban_keep_scroll()
        if old_state == STATE_DONE:
            self._extend_task_due_for(checkpoint_id)

    def _extend_task_due_for(self, checkpoint_id: int):
        """A checkpoint which is not completed anymore counts again: checkpoints waiting
        for it may have to move, and if it's due after the task, the due date of the
        task moves (see _settle_dates)."""
        checkpoint = next((c for c in get_checkpoints(self.task_id)
                           if c["id"] == checkpoint_id), None)
        if checkpoint and not checkpoint["completed"]:
            self._settle_dates(checkpoint["name"], checkpoint.get("due_date"))

    def _move_checkpoint(self, checkpoint_id: int, direction: str):
        move_checkpoint(self.task_id, checkpoint_id, direction)
        self._reload_kanban_keep_scroll()

    def _edit_checkpoint(self, checkpoint: dict, checkpoints: list):
        regular = [c for c in checkpoints if not c.get("is_final")]
        empties = (not checkpoint.get("is_final") and len(regular) == 1
                   and len(checkpoints) == 2)
        dialog = CheckpointDialog(self.window, checkpoint,
                                  can_delete=can_delete_checkpoint(checkpoint, checkpoints),
                                  empties_kanban=empties,
                                  checkpoints=checkpoints, deps=self._deps)
        self.window.wait_window(dialog.window)
        if dialog.result == "deleted":
            delete_checkpoint(checkpoint["id"])
            self._reload_kanban_keep_scroll()
        elif dialog.result:
            r = dialog.result
            update_checkpoint(checkpoint["id"], r["name"], r["checkpoint_type"],
                              r["start_date"], r["due_date"], r["remind_at"])
            if not checkpoint.get("is_final"):
                set_dependencies(checkpoint["id"], r["depends_on"])
            completed = bool(checkpoint["completed"])
            if (r.get("state") and r["checkpoint_type"] == "check"
                    and r["state"] != checkpoint_state(checkpoint)):
                set_checkpoint_state(checkpoint["id"], r["state"])
                completed = r["state"] == STATE_DONE
            self._reload_kanban_keep_scroll()
            self._settle_dates(r["name"], None if completed else r["due_date"])

    def _settle_dates(self, checkpoint_name: str, checkpoint_due: str | None):
        """After a checkpoint changed: checkpoints which would start before a checkpoint
        they depend on is due move later (down the whole chain), and the due date of the
        task moves to the latest due date of a checkpoint which isn't completed.
        checkpoint_due: the due date of the changed checkpoint, None when it's completed.
        All changes are listed in one message which has to be confirmed."""
        moved = apply_dependent_dates(self.task_id)
        dues = [d for d in [checkpoint_due] + [m["new_due"] for m in moved] if d]
        old_due = extend_task_due_date(self.task_id, max(dues)) if dues else None
        if not moved and not old_due:
            return
        if old_due:
            self.task["due_date"] = max(dues)
        self._reload_kanban_keep_scroll()

        lines = []
        if moved:
            lines.append("Checkpoints moved after the checkpoints they wait for:")
            for m in moved:
                parts = [f"start {m['old_start']} → {m['new_start']}" if m["old_start"] else "",
                         f"due {m['old_due']} → {m['new_due']}" if m["old_due"] else ""]
                lines.append(f"  • {m['name']}: " + ", ".join(p for p in parts if p))
        if old_due:
            if lines:
                lines.append("")
            if not moved:
                lines.append(f"Checkpoint \"{checkpoint_name}\" is due {checkpoint_due}, "
                             f"after the due date of the task.")
                lines.append("")
            lines.append(f"The due date of the task changes from {old_due} to {max(dues)}.")
        messagebox.showinfo("Dates Changed" if moved else "Task Due Date Changed",
                            "\n".join(lines), parent=self.window)

    def _add_checkpoint(self):
        dialog = CheckpointDialog(self.window, checkpoints=self._checkpoints, deps=self._deps)
        self.window.wait_window(dialog.window)
        if dialog.result:
            r = dialog.result
            new_id = add_checkpoint(self.task_id, r["name"], r["checkpoint_type"],
                                    r["start_date"], r["due_date"], r["remind_at"])
            if r["depends_on"]:
                set_dependencies(new_id, r["depends_on"])
            self._load_kanban()
            # Scroll down to show the new checkpoint
            if self._checkpoints_canvas:
                self._checkpoints_canvas.after(50,
                    lambda: self._checkpoints_canvas.yview_moveto(1.0))
            self._settle_dates(r["name"], r["due_date"])

    # Panel: Notes

    def _build_notes_panel(self, parent):
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)

        hdr = tk.Frame(parent, bg=COLORS["panel"])
        hdr.grid(row=0, column=0, sticky="ew")
        tk.Label(hdr, text="NOTES", font=FONT_HEADING,
                 bg=COLORS["panel"], fg=COLORS["accent"],
                 padx=12, pady=8).pack(side="left")
        make_button(hdr, "+ New", self._new_note, small=True).pack(side="right", padx=8, pady=6)

        container, _, self.notes_inner = make_scroll_area(parent)
        container.grid(row=1, column=0, sticky="nsew", pady=(4, 0))

    def _load_notes(self):
        for w in self.notes_inner.winfo_children():
            w.destroy()

        notes = get_notes(self.task_id)

        if not notes:
            tk.Label(
                self.notes_inner, text="No existing notes.",
                font=FONT_SMALL, bg=COLORS["bg"], fg=COLORS["text_dim"],
                pady=12
            ).pack()
            return

        for note in notes:
            self._make_note_row(note)

    def _make_note_row(self, note: dict):
        row = tk.Frame(self.notes_inner, bg=COLORS["card"], pady=6, padx=10, cursor="hand2")
        row.pack(fill="x", pady=2)

        # Line 1: title (left) + edit icon + date (right)
        header_row = tk.Frame(row, bg=COLORS["card"])
        header_row.pack(fill="x")

        title_lbl = tk.Label(header_row, text=note["title"], font=FONT_BODY,
                             bg=COLORS["card"], fg=COLORS["text"], anchor="w")
        title_lbl.pack(side="left", fill="x", expand=True)

        edit_title_btn = make_icon_button(
            header_row, "✏",
            lambda n=note, lbl=title_lbl: self._edit_note_title(n, lbl),
            bg=COLORS["card"]
        )
        edit_title_btn.pack(side="right")

        # Date: updated if different from created, otherwise created
        if note.get("updated_at") and note["updated_at"] != note["created_at"]:
            dt_str = "updated: " + note["updated_at"][:16].replace("T", " ")
        else:
            dt_str = note["created_at"][:16].replace("T", " ")
        date_lbl = tk.Label(header_row, text=dt_str, font=FONT_SMALL,
                            bg=COLORS["card"], fg=COLORS["text_dim"])
        date_lbl.pack(side="right", padx=(0, 4))

        # Lines 2-3: note content preview
        preview_lbl = None
        preview = _note_preview(note.get("content") or "")
        if preview:
            preview_lbl = tk.Label(row, text=preview, font=FONT_SMALL,
                                   bg=COLORS["card"], fg=COLORS["text_dim"],
                                   anchor="w", justify="left")
            preview_lbl.pack(fill="x", pady=(2, 0))

        def open_note(e, n=note):
            nid = n["id"]
            editor = self._open_note_windows.get(nid)
            if editor is not None and widget_alive(editor):
                editor.window.lift()
                return

            def on_note_close(note_id=nid):
                self._open_note_windows.pop(note_id, None)
                self._load_notes()

            self._open_note_windows[nid] = NoteEditorWindow(
                self.window, n, on_save=self._load_notes, on_close=on_note_close)

        # Click anywhere on the row except the edit icon opens the note
        for w in (row, header_row, title_lbl, date_lbl, preview_lbl):
            if w is not None:
                w.bind("<Button-1>", open_note)

        bind_hover(row, COLORS["card"], COLORS["card_hover"])

    def _new_note(self):
        dialog = NoteTitleDialog(self.window, "New Note", ok_text="Create")
        self.window.wait_window(dialog.window)
        if dialog.result:
            create_note(self.task_id, dialog.result)
            self._load_notes()

    def _edit_note_title(self, note: dict, title_lbl: tk.Label):
        dialog = NoteTitleDialog(self.window, "Edit Note Title", note["title"])
        self.window.wait_window(dialog.window)
        if dialog.result:
            new_title = dialog.result
            update_note(note["id"], new_title, note.get("content") or "")
            note["title"] = new_title
            title_lbl.config(text=new_title)
            # Note opened in the editor shows the new title as well
            editor = self._open_note_windows.get(note["id"])
            if editor is not None and widget_alive(editor):
                editor.set_title(new_title)

    # Panel: Links

    def _build_links_panel(self, parent):
        parent.columnconfigure(0, weight=1)

        tk.Frame(parent, bg=COLORS["border"], height=1).pack(fill="x", pady=(0, 6))

        hdr = tk.Frame(parent, bg=COLORS["panel"])
        hdr.pack(fill="x")
        tk.Label(hdr, text="LINKS", font=FONT_HEADING,
                 bg=COLORS["panel"], fg=COLORS["accent"],
                 padx=12, pady=6).pack(side="left")

        for label, ltype in [("+ File", "file"), ("+ Folder", "folder")]:
            make_button(hdr, label, lambda t=ltype: self._add_link(t),
                        small=True).pack(side="right", padx=(4, 8), pady=4)

        self.links_container = tk.Frame(parent, bg=COLORS["bg"])
        self.links_container.pack(fill="x", pady=(4, 0))

    def _load_links(self):
        for w in self.links_container.winfo_children():
            w.destroy()

        links = get_links(self.task_id)

        if not links:
            text = ("No links. Add a file or folder, or drop it here." if drop_available()
                    else "No links available. Add a file or folder.")
            tk.Label(
                self.links_container, text=text,
                font=FONT_SMALL, bg=COLORS["bg"], fg=COLORS["text_dim"],
                pady=6
            ).pack(side="left")
        else:
            for link in links:
                self._make_link_chip(link)
        enable_file_drop(self.links_frame, self._drop_links)

    def _drop_links(self, paths: list):
        """Files and folders dropped on the links panel become links."""
        for path in paths:
            path = os.path.normpath(path)
            link_type = "folder" if os.path.isdir(path) else "file"
            create_link(self.task_id, os.path.basename(path) or path, path, link_type)
        self._load_links()

    def _make_chip(self, container, text: str, tooltip: str, on_open, buttons: list):
        """Chip of a link or an attachment: click opens it, buttons = [(icon, command, font)]."""
        chip = tk.Frame(container, bg=COLORS["card"], padx=8, pady=4, cursor="hand2")
        chip.pack(side="left", padx=4, pady=4)

        label_lbl = tk.Label(chip, text=text, font=FONT_SMALL,
                             bg=COLORS["card"], fg=COLORS["text"])
        label_lbl.pack(side="left")

        for icon, command, icon_font in buttons:
            make_icon_button(chip, icon, command, bg=COLORS["card"],
                             font=icon_font, padx=3).pack(side="left")

        make_tooltip(chip, tooltip)
        for child in chip.winfo_children():
            make_tooltip(child, tooltip)

        # Click on chip (outside buttons) opens the path
        for w in (chip, label_lbl):
            w.bind("<Button-1>", lambda e: on_open())

        bind_hover(chip, COLORS["card"], COLORS["card_hover"])

    def _make_link_chip(self, link: dict):
        # A folder is marked with a trailing slash, like in a file listing
        text = f"{link['label']}/" if link["link_type"] == "folder" else link["label"]
        self._make_chip(
            self.links_container, text, link["path"],
            on_open=lambda p=link["path"]: open_path(p, parent=self.window),
            buttons=[
                ("✏", lambda l=dict(link): self._edit_link(l), FONT_SMALL),
                ("×", lambda l=dict(link): self._delete_link(l), FONT_BODY),
            ]
        )

    def _edit_link(self, link: dict):
        dialog = LinkEditDialog(self.window, link)
        self.window.wait_window(dialog.window)
        if dialog.result:
            update_link(link["id"], dialog.result["label"],
                        dialog.result["path"], link["link_type"])
            self._load_links()

    def _add_link(self, link_type: str):
        if link_type == "folder":
            path = filedialog.askdirectory(title="Select Folder", parent=self.window)
        else:
            path = filedialog.askopenfilename(title="Select File", parent=self.window)

        if not path:
            return

        path = os.path.normpath(path)
        label = os.path.basename(path) or path

        create_link(self.task_id, label, path, link_type)
        self._load_links()

    def _delete_link(self, link: dict):
        if not messagebox.askyesno(
            "Delete Link",
            f"Delete link?\n\n{link['label']}\n{link['path']}",
            parent=self.window
        ):
            return
        delete_link(link["id"])
        self._load_links()

    # Panel: Attachments

    def _build_attachments_panel(self, parent):
        parent.columnconfigure(0, weight=1)

        tk.Frame(parent, bg=COLORS["border"], height=1).pack(fill="x", pady=(0, 6))

        hdr = tk.Frame(parent, bg=COLORS["panel"])
        hdr.pack(fill="x")
        tk.Label(hdr, text="ATTACHMENTS", font=FONT_HEADING,
                 bg=COLORS["panel"], fg=COLORS["accent"],
                 padx=12, pady=6).pack(side="left")
        make_button(hdr, "+ Add file", self._add_attachment,
                    small=True).pack(side="right", padx=(4, 8), pady=4)
        self.deleted_btn = make_button(hdr, "", self._show_deleted_attachments,
                                       kind="secondary", small=True)

        self.attachments_container = tk.Frame(parent, bg=COLORS["bg"])
        self.attachments_container.pack(fill="x", pady=(4, 0))

    def _load_attachments(self):
        for w in self.attachments_container.winfo_children():
            w.destroy()

        all_attachments = get_attachments(self.task_id, include_deleted=True)
        attachments = [a for a in all_attachments if not a["deleted"]]
        deleted_count = len(all_attachments) - len(attachments)

        # "Deleted (N)" only when there is something to restore
        if deleted_count:
            self.deleted_btn.config(text=f"Deleted ({deleted_count})")
            self.deleted_btn.pack(side="right", padx=(4, 0), pady=4)
        else:
            self.deleted_btn.pack_forget()

        if not attachments:
            text = ("No attachments. Add files or drop them here." if drop_available()
                    else "No attachments.")
            tk.Label(
                self.attachments_container, text=text,
                font=FONT_SMALL, bg=COLORS["bg"], fg=COLORS["text_dim"],
                pady=6
            ).pack(side="left")
        else:
            for att in attachments:
                self._make_attachment_chip(att)
        enable_file_drop(self.attachments_frame, self._attach_files)

    def _make_attachment_chip(self, att: dict):
        path = resolve_attachment_path(att["stored_path"])
        self._make_chip(
            self.attachments_container, att['filename'], path,
            on_open=lambda p=path: open_path(p, parent=self.window),
            buttons=[("×", lambda a=dict(att): self._delete_attachment(a), FONT_BODY)]
        )

    def _attachments_dir(self) -> str:
        """Returns attachments folder of this task. A folder which the task already
        uses is kept, also when the task title was changed in the meantime."""
        for att in get_attachments(self.task_id, include_deleted=True):
            folder = os.path.dirname(resolve_attachment_path(att["stored_path"]))
            if os.path.basename(folder) == "deleted":
                folder = os.path.dirname(folder)
            return folder
        return get_attachment_dir(self.task_id, self.task["title"])

    def _add_attachment(self):
        paths = filedialog.askopenfilenames(title="Select Files to Attach", parent=self.window)
        if paths:
            self._attach_files(paths)

    def _attach_files(self, paths):
        """Copies files into the attachments folder of the task (dialog or drag and drop)."""
        folders = [p for p in paths if os.path.isdir(p)]
        paths = [p for p in paths if not os.path.isdir(p)]
        if folders:
            messagebox.showinfo(
                "Attachments",
                "Folders can't be attached. Add them as links instead:\n\n"
                + "\n".join(folders),
                parent=self.window
            )
        if not paths:
            return

        task_dir = self._attachments_dir()
        os.makedirs(task_dir, exist_ok=True)

        for src_path in paths:
            dest_path = unique_path(os.path.join(task_dir, os.path.basename(src_path)))
            try:
                shutil.copy2(src_path, dest_path)
                create_attachment(self.task_id, os.path.basename(dest_path), dest_path)
            except Exception as ex:
                messagebox.showerror(
                    "Error",
                    f"Failed to attach the file:\n{src_path}\n\n{ex}",
                    parent=self.window
                )

        self._load_attachments()

    def _delete_attachment(self, att: dict):
        if not messagebox.askyesno(
            "Delete Attachment",
            f"Delete attachment?\n\n{att['filename']}\n\n"
            "The file will be moved to the 'deleted' folder; "
            "you can restore it later with the 'Deleted' button.",
            parent=self.window
        ):
            return

        src = resolve_attachment_path(att["stored_path"])
        deleted_dir = os.path.join(os.path.dirname(src), "deleted")

        try:
            os.makedirs(deleted_dir, exist_ok=True)
            dest = unique_path(os.path.join(deleted_dir, os.path.basename(src)))
            if os.path.exists(src):
                os.replace(src, dest)
            soft_delete_attachment(att["id"], dest)
        except Exception as ex:
            messagebox.showerror(
                "Error",
                f"Failed to delete attachment:\n{ex}",
                parent=self.window
            )
            return

        self._load_attachments()

    def _show_deleted_attachments(self):
        dialog = DeletedAttachmentsDialog(self.window, self.task_id)
        self.window.wait_window(dialog.window)
        if dialog.changed:
            self._load_attachments()

    # Start and due dates, duplicate

    def _update_due_label(self):
        due = self.task.get("due_date")
        finished = getattr(self, "_finished", False)
        self.due_label.config(text=due_text(due, finished), fg=due_color(due, finished))
        checkpoints = getattr(self, "_checkpoints", [])
        done, total = checkpoint_progress(checkpoints)
        doing = in_progress_count(checkpoints)
        self.start_label.config(text=start_text(self.task.get("start_date"), finished),
                                fg=start_color(self.task.get("start_date"), done or doing))
        self.remind_label.config(text="" if finished else _pending_reminder_text(self.task))
        # Status, progress and days left depend on the dates as well
        self.progress_label.config(text=progress_text(
            task_status(self.task, checkpoints), done, total, due, doing))

    def _duplicate(self):
        if not messagebox.askyesno(
            "Duplicate Task",
            f"Create a copy of \"{self.task['title']}\"?\n\n"
            "The copy gets the description, start and due dates, checkpoints "
            "(not completed, with their dates) and links. "
            "Notes and attachments are not copied.",
            parent=self.window
        ):
            return
        new_id = duplicate_task(self.task_id)
        if new_id and self.open_task:
            self.open_task(new_id)

    # Loading Everything / closing

    def _load_all(self):
        self._load_kanban()
        self._load_notes()
        self._load_links()
        self._load_attachments()

    def _note_editors(self) -> list:
        """Returns note editor windows which are open now."""
        self._open_note_windows = {nid: ed for nid, ed in self._open_note_windows.items()
                                   if widget_alive(ed)}
        return list(self._open_note_windows.values())

    def rebuild(self):
        """Builds content of the window again with colors of the active theme.
        The window and note editors opened from it stay open."""
        for w in self.window.winfo_children():
            if not isinstance(w, tk.Toplevel):
                w.destroy()
        self.window.configure(bg=COLORS["bg"])
        self._build_ui()
        self._load_all()
        for editor in self._note_editors():
            editor.rebuild()

    def reload(self):
        """Reads the task again after the database content was replaced.
        The window is closed if the task does not exist anymore."""
        self.task = get_task(self.task_id)
        if not self.task:
            self.window.destroy()
            return
        existing = {n["id"] for n in get_notes(self.task_id)}
        for editor in self._note_editors():
            if editor.note["id"] not in existing:
                editor.window.destroy()
        self.rebuild()

    def save_open_notes(self):
        """Saves unsaved changes of all notes opened from this window."""
        for editor in self._note_editors():
            editor.save_if_changed()

    def close(self):
        """Closes the window; unsaved notes are saved first."""
        self.save_open_notes()
        if self.on_close:
            self.on_close()
        self.window.destroy()

    def _edit_task_info(self):
        dialog = EditTaskDialog(self.window, self.task["title"],
                                self.task.get("description") or "",
                                self.task.get("due_date") or "",
                                self.task.get("start_date") or "",
                                latest_checkpoint_due(get_checkpoints(self.task_id)),
                                reminder_text(self.task.get("remind_at")))
        self.window.wait_window(dialog.window)
        if dialog.result:
            new_title = dialog.result["title"]
            new_desc  = dialog.result["description"]
            new_due   = dialog.result["due_date"]
            new_start = dialog.result["start_date"]
            new_remind = dialog.result["remind_at"]
            update_task(self.task_id, new_title, new_desc, new_due, new_start, new_remind)
            if new_remind != self.task.get("remind_at"):
                self.task["reminded"] = 0
            self.task["remind_at"] = new_remind
            self.task["title"]       = new_title
            self.task["description"] = new_desc
            self.task["due_date"]    = new_due
            self.task["start_date"]  = new_start
            self._update_due_label()
            self.window.title(new_title)
            self.title_label.config(text=new_title)
            self.desc_label.config(text=new_desc)
            if new_desc:
                self.desc_label.pack(side="left", before=self.edit_btn)
            else:
                self.desc_label.pack_forget()


def _dependency_text(checkpoint: dict, checkpoints: list, deps: dict, state: str) -> tuple:
    """(text, colour) about what the checkpoint waits for, ('', None) when nothing:
      "waiting for A, B"  not started, a checkpoint it depends on isn't completed
                          (red when one of them is overdue)
      "A not completed"   started or completed anyway (a checkpoint it depends on was
                          set back later): out of order, red
      "after A"           everything it waits for is completed"""
    preds = predecessors(checkpoint, checkpoints, deps)
    if not preds or state == STATE_DONE and not blockers(checkpoint, checkpoints, deps):
        return "", None
    waiting = blockers(checkpoint, checkpoints, deps)

    def names(items):
        shown = [c["name"] for c in items[:2]]
        return ", ".join(shown) + (f" +{len(items) - 2}" if len(items) > 2 else "")

    if waiting and state == STATE_TODO:
        today = date.today().isoformat()
        late = any(c.get("due_date") and c["due_date"] < today for c in waiting)
        return (f"waiting for {names(waiting)}" + (" (overdue)" if late else ""),
                COLORS["overdue"] if late else COLORS["idle"])
    if waiting:
        verb = "isn't" if len(waiting) == 1 else "aren't"
        return f"out of order: {names(waiting)} {verb} completed", COLORS["overdue"]
    if checkpoint.get("is_final"):
        return "", None
    return f"after {names(preds)}", COLORS["text_dim"]


def _pending_reminder_text(item: dict) -> str:
    """'reminder YYYY-MM-DD HH:MM' for a task or checkpoint whose reminder hasn't gone
    off yet, empty otherwise."""
    if not item.get("remind_at") or item.get("reminded"):
        return ""
    return "reminder " + reminder_text(item["remind_at"])


def latest_checkpoint_due(checkpoints: list) -> dict | None:
    """The not completed checkpoint with the latest due date, or None when there is none.
    A completed checkpoint never limits the dates of the task."""
    with_due = [c for c in checkpoints if c.get("due_date") and not c.get("completed")]
    return max(with_due, key=lambda c: c["due_date"]) if with_due else None


# Dialog: Add / Edit Checkpoint

class CheckpointDialog(Dialog):
    """Without checkpoint: adds a new one. With checkpoint: edits its name, type, state,
    dates, dependencies and reminder, or deletes it. checkpoints, deps: the other
    checkpoints of the task and their dependencies. result: None = cancelled, "deleted",
    or {name, checkpoint_type, state, start_date, due_date, remind_at, depends_on}."""

    def __init__(self, parent, checkpoint: dict = None, can_delete: bool = True,
                 empties_kanban: bool = False, checkpoints: list = None, deps: dict = None):
        self.checkpoint = checkpoint
        self.empties_kanban = empties_kanban
        self.checkpoints = checkpoints or []
        self.deps = deps or {}
        is_final = bool((checkpoint or {}).get("is_final"))
        super().__init__(parent, "Edit Checkpoint" if checkpoint else "Add Checkpoint")

        self.add_label("Checkpoint Name")
        self.name_var = self.add_entry(checkpoint["name"] if checkpoint else "", focus=True)

        current_type = checkpoint.get("checkpoint_type", "check") if checkpoint else "check"
        if is_final:
            # The final checkpoint is always a checkbox
            self.type_var = tk.StringVar(value=current_type)
            self.add_hint("Final checkpoint: always a checkbox, always at the end of the list.")
        else:
            self.add_label("Checkpoint Type")
            self.type_var = self.add_radios(CHECKPOINT_TYPES, current_type)

        # State of an existing checkbox, set directly (a click on it goes round the cycle)
        self.state_var = None
        if checkpoint and current_type == "check":
            self.add_label("State")
            self.state_var = self.add_radios(CHECKPOINT_STATE_CHOICES,
                                             checkpoint_state(checkpoint))

        self.add_label("Start date (optional)")
        self.start_var = self.add_entry((checkpoint or {}).get("start_date") or "")
        self.add_label("Due date (optional)")
        self.due_var = self.add_entry((checkpoint or {}).get("due_date") or "")
        self.add_hint(DATE_HINT)
        self.add_label("Reminder (optional)")
        self.remind_var = self.add_entry(reminder_text((checkpoint or {}).get("remind_at")))
        self.add_hint(REMINDER_HINT)

        # Checkpoints this one waits for
        self._candidates = [c for c in self.checkpoints if can_be_predecessor(c)
                            and c["id"] != (checkpoint or {}).get("id")]
        self.deps_list = None
        if is_final:
            self.add_hint("Waits for all the other checkpoints (counters excluded).")
        elif self._candidates:
            self.add_label("Waits for (optional; click to select or clear)")
            box = tk.Frame(self.form, bg=COLORS["bg"])
            box.pack(fill="x", pady=(2, 0))
            self.deps_list = tk.Listbox(
                box, selectmode="multiple", exportselection=False, activestyle="none",
                height=min(len(self._candidates), 6), font=FONT_BODY,
                bg=COLORS["card"], fg=COLORS["text"], relief="flat", highlightthickness=0,
                selectbackground=COLORS["accent2"], selectforeground=COLORS["bg"])
            self.deps_list.pack(side="left", fill="x", expand=True)
            if len(self._candidates) > 6:
                sb = tk.Scrollbar(box, orient="vertical", command=self.deps_list.yview)
                sb.pack(side="right", fill="y")
                self.deps_list.config(yscrollcommand=sb.set)
            current = set(self.deps.get((checkpoint or {}).get("id"), []))
            for i, c in enumerate(self._candidates):
                self.deps_list.insert("end", f"{c['checkpoint_order']}. {c['name']}")
                if c["id"] in current:
                    self.deps_list.selection_set(i)
            self.add_hint("It can't be started before they're completed, nor start before "
                          "they're due. Counters don't take part.")

        btn_row = self.add_buttons("Save" if checkpoint else "Add", self._confirm)

        if checkpoint:
            # A task needs at least one checkpoint to be finished
            del_btn = make_button(btn_row, "Delete", self._delete,
                                  kind="danger", enabled=can_delete)
            del_btn.pack(side="left")
            if not can_delete:
                make_tooltip(del_btn, "The final checkpoint can not be deleted."
                             if is_final else
                             "The last checkpoint of a task can not be deleted.")

    def _confirm(self):
        name = self.name_var.get().strip()
        if not name:
            return
        try:
            start_date, due_date = parse_date_range(self.start_var.get(), self.due_var.get())
            remind_at = read_reminder_field(self.remind_var.get())
        except ValueError as ex:
            self.show_error(str(ex))
            return
        checkpoint_type = self.type_var.get()
        depends_on = []
        if self.deps_list is not None and checkpoint_type == "check":
            depends_on = [self._candidates[i]["id"] for i in self.deps_list.curselection()]
        own_id = (self.checkpoint or {}).get("id")
        error = dependency_error(own_id, depends_on, self.checkpoints, self.deps)
        if error:
            self.show_error(error)
            return

        # The checkpoint as it would be saved, to check it against what it waits for
        state = self.state_var.get() if self.state_var else None
        planned = dict(self.checkpoint or {"id": own_id, "checkpoint_order": 0, "completed": 0},
                       checkpoint_type=checkpoint_type, start_date=start_date,
                       due_date=due_date)
        deps = dict(self.deps)
        if not planned.get("is_final"):
            deps[own_id] = depends_on
        waiting = blockers(planned, self.checkpoints, deps)
        current_state = checkpoint_state(self.checkpoint) if self.checkpoint else STATE_TODO
        if waiting and state not in (None, STATE_TODO) and state != current_state:
            self.show_error("It can't be started or completed before: "
                            + ", ".join(c["name"] for c in waiting) + ".")
            return
        limit = earliest_start(planned, self.checkpoints, deps)
        anchor = start_date or due_date
        if limit and anchor and anchor < limit[0] and state != STATE_DONE:
            field = "Start date" if start_date else "Due date"
            self.show_error(f"{field} can't be before {limit[0]}, the due date of "
                            f"\"{limit[1]['name']}\" it waits for.")
            return

        self.result = {"name": name, "checkpoint_type": checkpoint_type,
                       "start_date": start_date, "due_date": due_date, "remind_at": remind_at,
                       "state": state, "depends_on": depends_on}
        self.window.destroy()

    def _delete(self):
        after = ("It's the only checkpoint before the final one, so the final checkpoint "
                 "is deleted too and the kanban will be empty."
                 if self.empties_kanban else
                 "Remaining checkpoints will be automatically renumbered.")
        if messagebox.askyesno(
            "Delete Checkpoint",
            f"Are you sure you want to delete the checkpoint:\n\n\"{self.checkpoint['name']}\"?\n\n"
            + after,
            parent=self.window
        ):
            self.result = "deleted"
            self.window.destroy()


# Dialog: Note Title (new note / rename)

class NoteTitleDialog(Dialog):
    """result: the entered title, or None if cancelled."""

    def __init__(self, parent, title: str, current_title: str = "", ok_text: str = "Save"):
        super().__init__(parent, title, width=400)
        self.add_label("Note Title")
        self.title_var = self.add_entry(current_title, focus=True)
        self.add_buttons(ok_text, self._confirm)

    def _confirm(self):
        title = self.title_var.get().strip()
        if not title:
            return
        self.result = title
        self.window.destroy()


# Dialog: Edit Task Title and Description

class EditTaskDialog(Dialog):
    def __init__(self, parent, current_title: str, current_desc: str, current_due: str = "",
                 current_start: str = "", latest_checkpoint: dict = None,
                 current_remind: str = ""):
        # Checkpoint with the latest due date: the due date of the task can't be earlier
        self.latest_checkpoint = latest_checkpoint
        super().__init__(parent, "Edit Task", width=460)

        self.add_label("Title *")
        self.title_var = self.add_entry(current_title, focus=True)

        self.add_label("Description (optional)")
        self.desc_text = self.add_text(current_desc, height=4)

        self.add_label("Start date (optional)")
        self.start_var = self.add_entry(current_start)
        self.add_label("Due date (optional)")
        self.due_var = self.add_entry(current_due)
        self.add_hint(DATE_HINT)
        self.add_label("Reminder (optional)")
        self.remind_var = self.add_entry(current_remind)
        self.add_hint(REMINDER_HINT)

        self.add_buttons("Save", self._confirm)

    def _confirm(self):
        title = self.title_var.get().strip()
        if not title:
            return
        try:
            start_date, due_date = parse_date_range(self.start_var.get(), self.due_var.get())
            remind_at = read_reminder_field(self.remind_var.get())
        except ValueError as ex:
            self.show_error(str(ex))
            return
        latest = self.latest_checkpoint
        if due_date and latest and due_date < latest["due_date"]:
            self.show_error(f"Due date can't be before {latest['due_date']}, the due date of "
                            f"checkpoint \"{latest['name']}\".")
            return
        self.result = {
            "title":       title,
            "description": self.desc_text.get("1.0", "end").strip(),
            "start_date":  start_date,
            "due_date":    due_date,
            "remind_at":   remind_at,
        }
        self.window.destroy()


# Dialog: Deleted attachments

class DeletedAttachmentsDialog:
    """Deleted attachments of a task with buttons to open or restore them.
    changed = True when something was restored."""

    def __init__(self, parent, task_id: int):
        self.task_id = task_id
        self.changed = False

        self.window = tk.Toplevel(parent)
        self.window.title("Deleted Attachments")
        self.window.configure(bg=COLORS["bg"])
        self.window.minsize(460, 200)
        self.window.transient(parent)
        remember_geometry(self.window, "deleted_attachments", "520x320", size_only=True)

        tk.Label(self.window, text="Deleted Attachments", font=FONT_HEADING,
                 bg=COLORS["bg"], fg=COLORS["accent"], pady=12, padx=20).pack(anchor="w")
        tk.Frame(self.window, bg=COLORS["accent"], height=1).pack(fill="x")

        container, _, self.inner = make_scroll_area(self.window)
        container.pack(fill="both", expand=True, padx=16, pady=12)
        self.window.bind("<Escape>", lambda e: self.window.destroy())
        grab_when_visible(self.window)
        self._load()

    def _load(self):
        for w in self.inner.winfo_children():
            w.destroy()
        deleted = [a for a in get_attachments(self.task_id, include_deleted=True) if a["deleted"]]
        if not deleted:
            tk.Label(self.inner, text="No deleted attachments.", font=FONT_SMALL,
                     bg=COLORS["bg"], fg=COLORS["text_dim"], pady=20).pack()
            return
        for att in deleted:
            path = resolve_attachment_path(att["stored_path"])
            exists = os.path.exists(path)
            row = tk.Frame(self.inner, bg=COLORS["card"], padx=10, pady=6)
            row.pack(fill="x", pady=2)
            tk.Label(row, text=att["filename"], font=FONT_BODY, bg=COLORS["card"],
                     fg=COLORS["text"] if exists else COLORS["text_dim"]).pack(side="left")
            if not exists:
                tk.Label(row, text="  (file missing)", font=FONT_SMALL, bg=COLORS["card"],
                         fg=COLORS["overdue"]).pack(side="left")
                continue
            make_button(row, "Restore", lambda a=att: self._restore(a),
                        small=True).pack(side="right")
            make_button(row, "Open", lambda p=path: open_path(p, parent=self.window),
                        kind="secondary", small=True).pack(side="right", padx=(0, 4))

    def _restore(self, att: dict):
        """Moves the file back from the 'deleted' subfolder and marks it active."""
        src = resolve_attachment_path(att["stored_path"])
        folder = os.path.dirname(src)
        if os.path.basename(folder) == "deleted":
            folder = os.path.dirname(folder)
        dest = unique_path(os.path.join(folder, att["filename"]))
        try:
            os.replace(src, dest)
            restore_attachment(att["id"], dest)
        except Exception as ex:
            messagebox.showerror("Error", f"Failed to restore the attachment:\n{ex}",
                                 parent=self.window)
            return
        self.changed = True
        self._load()


# Dialog: Edit Link

class LinkEditDialog(Dialog):
    def __init__(self, parent, link: dict):
        super().__init__(parent, "Edit Link", width=460)

        self.add_label("Label")
        self.label_var = self.add_entry(link["label"], focus=True)

        self.add_label("Path")
        self.path_var = self.add_entry(link["path"])

        self.add_buttons("Save", self._save)

    def _save(self):
        label = self.label_var.get().strip()
        path  = self.path_var.get().strip()
        if not label or not path:
            return
        self.result = {"label": label, "path": path}
        self.window.destroy()


# Note Editor Window

class NoteEditorWindow:
    def __init__(self, parent, note: dict, on_save=None, on_close=None):
        self.note     = note
        self.on_save  = on_save
        self.on_close = on_close
        self._edit_mode = False

        self.window = tk.Toplevel(parent)
        self.window.title(note["title"])
        self.window.configure(bg=COLORS["bg"])
        self.window.minsize(500, 350)
        remember_geometry(self.window, "note", "700x520", size_only=True)

        self.window.protocol("WM_DELETE_WINDOW", self._on_close)

        self._build_ui()
        self._render_preview()

    def _on_close(self):
        if self.has_unsaved_changes():
            answer = messagebox.askyesnocancel(
                "Unsaved Changes",
                "You have unsaved changes in the note.\n\nDo you want to save them?",
                parent=self.window
            )
            if answer is None:
                return
            elif answer:
                self._save()
        if self.on_close:
            self.on_close()
        self.window.destroy()

    def has_unsaved_changes(self) -> bool:
        if not self._edit_mode:
            return False
        return self.editor_text.get("1.0", "end-1c") != (self.note.get("content") or "")

    def save_if_changed(self):
        """Saves the note if it has unsaved changes, when the window is closed
        from outside (task window or application closed)."""
        if self.has_unsaved_changes():
            self._save()

    def set_title(self, title: str):
        """Shows new title of the note in the window."""
        self.note["title"] = title
        self.window.title(title)
        self.title_label.config(text=title)

    def rebuild(self):
        """Builds content of the window again with colors of the active theme.
        Text which is being edited and the cursor position are kept."""
        editing = self._edit_mode
        if editing:
            text   = self.editor_text.get("1.0", "end-1c")
            cursor = self.editor_text.index("insert")

        for w in self.window.winfo_children():
            if not isinstance(w, tk.Toplevel):
                w.destroy()
        self.window.configure(bg=COLORS["bg"])
        self._edit_mode = False
        self._build_ui()
        self._render_preview()

        if editing:
            self._enter_edit_mode()
            self.editor_text.delete("1.0", "end")
            self.editor_text.insert("1.0", text)
            self.editor_text.mark_set("insert", cursor)

    def _build_ui(self):
        hdr = tk.Frame(self.window, bg=COLORS["panel"])
        hdr.pack(fill="x")

        self.title_label = tk.Label(
            hdr, text=self.note["title"],
            font=FONT_HEADING, bg=COLORS["panel"],
            fg=COLORS["accent"], padx=16, pady=10
        )
        self.title_label.pack(side="left")

        dt = self.note["created_at"][:16].replace("T", "  ")
        tk.Label(
            hdr, text=dt,
            font=FONT_SMALL, bg=COLORS["panel"],
            fg=COLORS["text_dim"], padx=8
        ).pack(side="left")

        self.mode_btn = make_button(hdr, "✏ Edit", self._toggle_mode, small=True)
        self.mode_btn.pack(side="right", padx=12, pady=8)

        tk.Frame(self.window, bg=COLORS["accent"], height=2).pack(fill="x")

        self.toolbar = tk.Frame(self.window, bg=COLORS["panel"])
        self._build_toolbar()

        self.content_frame = tk.Frame(self.window, bg=COLORS["bg"])
        self.content_frame.pack(fill="both", expand=True, padx=12, pady=8)
        self.content_frame.rowconfigure(0, weight=1)
        self.content_frame.columnconfigure(0, weight=1)

        self.preview_text = tk.Text(
            self.content_frame,
            font=FONT_BODY, bg=COLORS["card"], fg=COLORS["text"],
            relief="flat", wrap="word", padx=12, pady=8,
            state="disabled", cursor="arrow"
        )
        self.preview_text.grid(row=0, column=0, sticky="nsew")

        self.editor_text = tk.Text(
            self.content_frame,
            font=mono_font(10), bg=COLORS["panel"], fg=COLORS["text"],
            insertbackground=COLORS["text"],
            relief="flat", wrap="word", padx=12, pady=8
        )
        # One scrollbar for both views; it scrolls the visible one
        sb = tk.Scrollbar(self.content_frame, orient="vertical",
                          command=lambda *args: self._visible_text().yview(*args))
        sb.grid(row=0, column=1, sticky="ns")
        self.preview_text.configure(yscrollcommand=sb.set)
        self.editor_text.configure(yscrollcommand=sb.set)

    def _visible_text(self) -> tk.Text:
        return self.editor_text if self._edit_mode else self.preview_text

    def _build_toolbar(self):
        tools = [
            ("B",  font(10, "bold"),   self._fmt_bold),
            ("I",  font(10, "italic"), self._fmt_italic),
            ("S",  font(10),           self._fmt_strike),
            ("H",  font(10, "bold underline"), self._fmt_highlight),
        ]
        for symbol, tool_font, cmd in tools:
            btn = tk.Label(
                self.toolbar, text=symbol, font=tool_font,
                bg=COLORS["panel"], fg=COLORS["text"],
                padx=10, pady=4, cursor="hand2", relief="flat"
            )
            btn.pack(side="left", padx=2, pady=4)
            btn.bind("<Button-1>", lambda e, c=cmd: c())
            btn.bind("<Enter>", lambda e, b=btn: b.config(bg=COLORS["card_hover2"]))
            btn.bind("<Leave>", lambda e, b=btn: b.config(bg=COLORS["panel"]))

        tk.Frame(self.toolbar, bg=COLORS["border"], width=1).pack(side="left", fill="y", padx=6)

        tk.Label(
            self.toolbar,
            text="**bold**  *italic*  ~~strikethrough~~",
            font=FONT_SMALL, bg=COLORS["panel"], fg=COLORS["text_dim"],
            padx=8
        ).pack(side="left")

    def _toggle_mode(self):
        if self._edit_mode:
            self._save()
        else:
            self._enter_edit_mode()

    def _enter_edit_mode(self):
        self._edit_mode = True
        self.mode_btn.config(text="Save")

        self.editor_text.delete("1.0", "end")
        self.editor_text.insert("1.0", self.note.get("content") or "")

        self.toolbar.pack(fill="x", before=self.content_frame)
        self.preview_text.grid_remove()
        self.editor_text.grid(row=0, column=0, sticky="nsew")
        self.editor_text.focus_set()

    def _save(self):
        content = self.editor_text.get("1.0", "end-1c")
        update_note(self.note["id"], self.note["title"], content)
        self.note["content"] = content
        self._edit_mode = False
        self.mode_btn.config(text="✏ Edit")

        self.toolbar.pack_forget()
        self.editor_text.grid_remove()
        self.preview_text.grid(row=0, column=0, sticky="nsew")

        self._render_preview()
        if self.on_save:
            self.on_save()

    # Markdown preview
    # Every piece of text gets one tag describing all its formats together
    # (e.g. "bold_hl_hexFFD700"), configured on first use in _configure_combo_tag.

    _PATTERNS = [
        (re.compile(r'==(#[0-9A-Fa-f]{6})==(.*?)=='), "highlight"),
        (re.compile(r'\*\*\*(.*?)\*\*\*'),            "bold_italic"),
        (re.compile(r'\*\*(.*?)\*\*'),                "bold"),
        (re.compile(r'\*([^*]+?)\*'),                 "italic"),
        (re.compile(r'~~(.*?)~~'),                    "strikethrough"),
    ]

    def _render_preview(self):
        content = self.note.get("content") or ""
        self.preview_text.configure(state="normal")
        self.preview_text.delete("1.0", "end")

        for line in content.split("\n"):
            self._parse_segment(line, frozenset())
            self.preview_text.insert("end", "\n")

        self.preview_text.configure(state="disabled")

    def _parse_segment(self, text: str, active_tags: frozenset):
        if not text:
            return

        earliest_match = None
        earliest_pattern_type = None

        for pat, ptype in self._PATTERNS:
            m = pat.search(text)
            if m and (earliest_match is None or m.start() < earliest_match.start()):
                earliest_match = m
                earliest_pattern_type = ptype

        if earliest_match is None:
            self._insert_text(text, active_tags)
            return

        if earliest_match.start() > 0:
            self._insert_text(text[:earliest_match.start()], active_tags)

        if earliest_pattern_type == "highlight":
            color    = earliest_match.group(1)
            inner    = earliest_match.group(2)
            new_tags = active_tags | {f"hl_{color.replace('#', 'hex')}"}
        else:
            inner    = earliest_match.group(1)
            new_tags = active_tags | {earliest_pattern_type}

        self._parse_segment(inner, new_tags)

        rest = text[earliest_match.end():]
        if rest:
            self._parse_segment(rest, active_tags)

    def _insert_text(self, text: str, tags: frozenset):
        if not text:
            return
        if not tags:
            self.preview_text.insert("end", text)
            return
        tag_list = sorted(tags)
        combo_key = "_".join(tag_list)
        if combo_key not in self.preview_text.tag_names():
            self._configure_combo_tag(combo_key, tag_list)
        self.preview_text.insert("end", text, combo_key)

    def _configure_combo_tag(self, combo_key: str, tag_list: list):
        font_bold   = "bold"          in tag_list or "bold_italic" in tag_list
        font_italic = "italic"        in tag_list or "bold_italic" in tag_list
        overstrike  = "strikethrough" in tag_list

        style = " ".join(s for s, on in (("bold", font_bold), ("italic", font_italic)) if on)
        kwargs = {"font": font(10, style) if style else font(10),
                  "overstrike": overstrike}

        hl_tag = next((t for t in tag_list if t.startswith("hl_hex")), None)
        if hl_tag:
            kwargs["background"] = "#" + hl_tag[len("hl_hex"):]
            kwargs["foreground"] = "#1a1a2e"

        self.preview_text.tag_configure(combo_key, **kwargs)

    # Formatting toolbar

    def _wrap_selection(self, marker_open: str, marker_close: str = None):
        if marker_close is None:
            marker_close = marker_open
        try:
            sel_start = self.editor_text.index("sel.first")
            sel_end   = self.editor_text.index("sel.last")
            selected  = self.editor_text.get(sel_start, sel_end)
            self.editor_text.delete(sel_start, sel_end)
            self.editor_text.insert(sel_start, f"{marker_open}{selected}{marker_close}")
        except tk.TclError:
            self.editor_text.insert("insert", f"{marker_open}text{marker_close}")

    def _fmt_bold(self):    self._wrap_selection("**")
    def _fmt_italic(self):  self._wrap_selection("*")
    def _fmt_strike(self):  self._wrap_selection("~~")

    def _fmt_highlight(self):
        picker = HighlightColorPicker(self.window, HIGHLIGHT_COLORS)
        self.window.wait_window(picker.window)
        if picker.result:
            self._wrap_selection(f"=={picker.result}==", "==")


# Background Color Picker

class HighlightColorPicker:
    def __init__(self, parent, colors: list):
        self.result = None

        self.window = tk.Toplevel(parent)
        self.window.title("Select Background Color")
        self.window.configure(bg=COLORS["bg"])
        self.window.geometry("320x100")
        self.window.resizable(False, False)
        self.window.transient(parent)
        grab_when_visible(self.window)

        tk.Label(
            self.window, text="Select Color:",
            font=FONT_BODY, bg=COLORS["bg"], fg=COLORS["text"],
            padx=12, pady=8
        ).pack(anchor="w")

        row = tk.Frame(self.window, bg=COLORS["bg"])
        row.pack(padx=12)

        for hex_color, name in colors:
            swatch = tk.Label(
                row, text="  ", bg=hex_color,
                width=4, relief="flat", cursor="hand2",
                padx=2, pady=10
            )
            swatch.pack(side="left", padx=3)
            make_tooltip(swatch, name)
            swatch.bind("<Button-1>", lambda e, c=hex_color: self._pick(c))

        self.window.bind("<Escape>", lambda e: self.window.destroy())

    def _pick(self, color: str):
        self.result = color
        self.window.destroy()


# Helpers

def _note_preview(content: str, max_lines: int = 2, max_chars: int = 78) -> str:
    """Returns a preview of the note content: max_lines lines of max_chars characters.
    Removes markdown tags (same syntax as the note preview) before displaying."""
    if not content:
        return ""
    text = re.sub(r'==(#[0-9A-Fa-f]{6})==(.*?)==', r'\2', content)
    text = re.sub(r'\*\*\*(.*?)\*\*\*', r'\1', text)
    text = re.sub(r'\*\*(.*?)\*\*',     r'\1', text)
    text = re.sub(r'\*([^*]+?)\*',      r'\1', text)
    text = re.sub(r'~~(.*?)~~',         r'\1', text)

    lines = [l for l in text.split('\n') if l.strip()]
    preview = []
    for line in lines[:max_lines]:
        if len(line) > max_chars:
            line = line[:max_chars - 1] + "…"
        preview.append(line)
    return '\n'.join(preview)
