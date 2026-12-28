import json

import flet as ft


class Via:
    def __init__(self, view, mesnet=False):
        self.view = view
        self.mesnet = mesnet
        self.label = ft.Text(max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)
        self.button = ft.TextButton(self.label, icon=ft.Icons.ROUTE, on_click=self.open)
        self.refresh()

    def refresh(self):
        cfg = self.view.engine.config
        route = cfg.chat_via or self.view.t("via_direct")
        if self.mesnet and not (cfg.mesnet_override and cfg.chat_via):
            route = self.view.t("via_auto")
        self.label.value = f"VIA: {route}"
        self.button.tooltip = route

    def open(self, _e):
        app, t = self.view.app, self.view.t
        cfg = self.view.engine.config
        try:
            presets = json.loads(cfg.via_presets)
        except ValueError:
            presets = {}
        if not isinstance(presets, dict):
            presets = {}
        presets = {k: v for k, v in presets.items() if isinstance(v, str)}
        path = ft.TextField(label=t("path"), value=cfg.chat_via, hint_text="KJOHN,KBANN,KBETH",
                            capitalization=ft.TextCapitalization.CHARACTERS, autocorrect=False)
        name = ft.TextField(label=t("via_name"), max_length=40)
        override = ft.Checkbox(label=t("via_override"), value=cfg.mesnet_override)
        rows = ft.Column(spacing=0)

        def select(key):
            name.value, path.value = key, presets[key]
            path.error = None

        def remove(key):
            if name.value == key:
                name.value = ""
            del presets[key]
            fill()

        def fill():
            rows.controls = [ft.Row([
                ft.TextButton(ft.Text(key), expand=True, on_click=lambda e, k=key: select(k)),
                ft.IconButton(ft.Icons.DELETE_OUTLINE, tooltip=t("via_remove"), on_click=lambda e, k=key: remove(k)),
            ]) for key in presets]

        def clear(_e):
            name.value = path.value = ""
            path.error = None
            override.value = False

        def save(_e):
            try:
                route = ",".join(map(str, cfg.via_path(path.value or "")))
            except ValueError as exc:
                path.error = str(exc)
                return
            key = (name.value or "").strip()
            if key and not route:
                path.error = t("via_required")
                return
            if key:
                presets[key] = route
            cfg.chat_via = route
            cfg.via_presets = json.dumps(presets)
            cfg.mesnet_override = bool(route and override.value)
            self.refresh()
            app.save_config_soon()
            app.pop_dialog()

        path.on_submit = save
        fill()
        app.show_dialog(ft.AlertDialog(
            title=ft.Text(t("path")), scrollable=True,
            content=ft.Column([ft.Text(t("via_help")), path, name, override, rows], tight=True, width=360),
            actions=[ft.TextButton(t("clear"), on_click=clear),
                     ft.TextButton(t("cancel"), on_click=lambda e: app.pop_dialog()),
                     ft.FilledButton(t("save"), on_click=save)]))
