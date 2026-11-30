# Window with reminders of tasks and checkpoints

import tkinter as tk

from reminders import reminder_text
from ui_helpers import (COLORS, FONT_HEADING, FONT_BODY, FONT_SMALL, font, make_button,
                        make_scroll_area, remember_geometry, bind_hover, due_text, due_color)


class ReminderWindow:
    """due: reminders which have just gone off; upcoming: the ones still waiting
    (shown when the list is opened from the tray menu). A click on a row opens its task.
    The window comes above other applications, also when the main window is hidden."""

    def __init__(self, parent, due: list, open_task, upcoming: list = None):
        self.open_task = open_task
        self.due = list(due)
        self.window = tk.Toplevel(parent)
        self.window.title("Reminders")
        self.window.configure(bg=COLORS["bg"])
        self.window.minsize(420, 200)
        remember_geometry(self.window, "reminders", "560x380", size_only=True)

        hdr = tk.Frame(self.window, bg=COLORS["panel"])
        hdr.pack(fill="x")
        tk.Label(hdr, text="REMINDERS", font=FONT_HEADING, bg=COLORS["panel"],
                 fg=COLORS["accent"], padx=16, pady=10).pack(side="left")
        tk.Frame(self.window, bg=COLORS["accent"], height=2).pack(fill="x")

        bar = tk.Frame(self.window, bg=COLORS["bg"], padx=16, pady=10)
        bar.pack(fill="x", side="bottom")
        make_button(bar, "Close", self.window.destroy, bold=True).pack(side="right")

        container, _, inner = make_scroll_area(self.window)
        container.pack(fill="both", expand=True, padx=16, pady=(10, 0))
        if due:
            self._group(inner, "Now", due, COLORS["overdue"])
        if upcoming is not None:
            if upcoming:
                self._group(inner, "Upcoming", upcoming, COLORS["accent2"])
            elif not due:
                tk.Label(inner, text="No reminders set.", font=FONT_BODY, bg=COLORS["bg"],
                         fg=COLORS["text_dim"], pady=24).pack()

        self.window.bind("<Escape>", lambda e: self.window.destroy())
        # Above other applications until the user gets to it
        self.window.attributes("-topmost", True)
        self.window.lift()
        self.window.focus_force()
        self.window.bind("<FocusIn>", self._drop_topmost, add="+")

    def _drop_topmost(self, event=None):
        try:
            self.window.attributes("-topmost", False)
        except tk.TclError:
            pass

    def _group(self, inner, title: str, items: list, color: str):
        tk.Label(inner, text=f"{title} ({len(items)})", font=font(10, "bold"),
                 bg=COLORS["bg"], fg=color).pack(anchor="w", pady=(8, 2))
        for item in items:
            self._make_row(inner, item)

    def _make_row(self, inner, item: dict):
        row = tk.Frame(inner, bg=COLORS["card"], padx=10, pady=6, cursor="hand2")
        row.pack(fill="x", pady=2)
        title = item["task_title"]
        if item["checkpoint"]:
            title += f"  ›  {item['checkpoint']}"
        labels = [
            tk.Label(row, text=reminder_text(item["remind_at"]), font=FONT_SMALL,
                     bg=COLORS["card"], fg=COLORS["text_dim"]),
            tk.Label(row, text=title, font=FONT_BODY, bg=COLORS["card"],
                     fg=COLORS["text"], anchor="w"),
        ]
        labels[0].pack(side="left", padx=(0, 10))
        labels[1].pack(side="left", fill="x", expand=True)
        if item.get("due_date"):
            labels.append(tk.Label(row, text=due_text(item["due_date"], False), font=FONT_SMALL,
                                   bg=COLORS["card"], fg=due_color(item["due_date"], False)))
            labels[-1].pack(side="right")

        def open_it(e=None, tid=item["task_id"]):
            self.open_task(tid)

        for w in [row] + labels:
            w.bind("<Button-1>", open_it)
            w.configure(cursor="hand2")
        bind_hover(row, COLORS["card"], COLORS["card_hover"])
