"""Guards for layout rules that went wrong once (seen on screenshots). They read the final cascade of web/style.css:
the last declaration of a property for a selector wins, as in the browser for equal specificity."""
import os
import re
import unittest

CSS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "style.css")


def _drop_at_blocks(text: str) -> str:
    """Remove @media / @keyframes / @property blocks (with nesting): these tests are about the normal rules,
    not about the «reduce motion» overrides that come after them."""
    out, i = [], 0
    while i < len(text):
        if text[i] == "@":
            brace = text.find("{", i)
            if brace == -1:
                break
            depth, j = 1, brace + 1
            while j < len(text) and depth:
                depth += (text[j] == "{") - (text[j] == "}")
                j += 1
            i = j
            continue
        out.append(text[i])
        i += 1
    return "".join(out)


def _rules() -> list[tuple[str, dict[str, str]]]:
    with open(CSS, encoding="utf-8-sig") as f:
        text = f.read()
    text = _drop_at_blocks(re.sub(r"/\*.*?\*/", "", text, flags=re.S))
    out = []
    for m in re.finditer(r"([^{}@]+)\{([^{}]*)\}", text):
        decl = dict((k.strip(), v.strip()) for k, v in re.findall(r"([\w-]+)\s*:\s*([^;]+);?", m.group(2)))
        for sel in m.group(1).split(","):
            out.append((" ".join(sel.split()), decl))
    return out


def final(selector: str, prop: str) -> str | None:
    value = None
    for sel, decl in _rules():
        if sel == selector and prop in decl:
            value = decl[prop]
    return value


class LayoutRules(unittest.TestCase):
    def test_names_wrap_instead_of_being_cut_with_dots(self):
        for sel in (".kb-fname", ".kb-fn", ".s-title", ".lib-name", ".doc-name", ".vc-opt-name"):
            with self.subTest(sel=sel):
                self.assertEqual(final(sel, "white-space"), "normal")
                self.assertEqual(final(sel, "text-overflow"), "clip")
                self.assertEqual(final(sel, "overflow-wrap"), "anywhere")

    def test_voice_option_hint_sits_under_the_name(self):
        self.assertEqual(final(".vc-opt-main", "display"), "block")
        self.assertEqual(final(".vc-opt-hint", "display"), "block")

    def test_voice_settings_cannot_push_the_panel_wider(self):
        self.assertEqual(final("#vc-block .set-group", "grid-template-columns"), "minmax(0, 1fr)")
        self.assertEqual(final("#vc-block .vc-grid", "grid-template-columns"), "minmax(0, 1fr) minmax(0, 1fr)")
        self.assertEqual(final("#settings .panel-body", "overflow-x"), "hidden")
        self.assertEqual(final("#vc-block .vc-sw", "flex-wrap"), "nowrap")

    def test_listen_button_does_not_use_the_global_label_class(self):
        with open(os.path.join(os.path.dirname(CSS), "app.js"), encoding="utf-8-sig") as f:
            js = f.read()
        self.assertNotIn('<span class="lbl">Слушать</span>', js)

    def test_short_messages_are_placed_above_the_input_bar(self):
        self.assertIn("--dock-up", final("#toast", "bottom") or "")
        self.assertIn("--dock-cx", final("#toast", "left") or "")
        self.assertIn("--dock-up", final("#undo-bar", "bottom") or "")
        self.assertIn("--dock-cx", final("#undo-bar", "left") or "")
        self.assertEqual(final("#toast", "white-space"), "normal")       # a long message wraps instead of running wide

    def test_the_viewer_text_is_reflowed_not_pre_wrapped(self):
        self.assertEqual(final(".v-text", "white-space"), "normal")
        self.assertEqual(final(".viewer-title span", "white-space"), "normal")
        self.assertEqual(final(".viewer-title span", "text-overflow"), "clip")

    def test_the_viewer_font_size_variable_is_not_shadowed_inside(self):
        self.assertIsNone(final(".viewer-body", "--v-size"))

    def test_settings_buttons_wrap_instead_of_touching_the_edge(self):
        self.assertEqual(final(".panel-foot .actions", "flex-wrap"), "wrap")
        self.assertEqual(final(".panel-foot .actions .btn", "min-width"), "0")
        self.assertEqual(final(".panel-foot .actions .btn", "white-space"), "normal")

    def test_interface_scaling_tracks_the_visible_scale_and_preserves_slider(self):
        with open(CSS, encoding="utf-8-sig") as f:
            css = f.read()
        self.assertRegex(css, r"@property\s+--s\s*\{[^}]*syntax:\s*'<number>'")
        self.assertNotIn("--s", final("#stage", "transition") or "")
        with open(os.path.join(os.path.dirname(CSS), "app.js"), encoding="utf-8-sig") as f:
            js = f.read()
        self.assertIn("cancelAnimationFrame(scaleFrame)", js)
        self.assertIn("scaleFrame = requestAnimationFrame(paint)", js)
        self.assertIn("stage.style.setProperty('--s', String(visibleScale))", js)
        self.assertIn("pane.scrollTop +=", js)
        self.assertNotIn("feedback(stage, [{scale:visualStart", js)
        self.assertIn("stage.toggleAttribute('data-scaled'", js)

    def test_listen_buttons_open_by_width_not_by_display(self):
        for sel in (".a-listen .a-dl", ".a-listen .a-rate", ".a-listen .a-stop"):
            with self.subTest(sel=sel):
                self.assertEqual(final(sel, "max-width"), "0")
                self.assertEqual(final(sel, "display"), "inline-flex")
                self.assertIn("max-width", final(sel, "transition") or "")
        self.assertEqual(final(".a-listen > .a-listen-main", "min-width"), "112px")   # the label never moves the row

    def test_the_balance_has_its_own_row_in_the_settings(self):
        self.assertEqual(final(".bal-row .balance-chip::before", "content"), "none")

    def test_widths_come_from_variables_the_resizers_set(self):
        self.assertIn("--pw", final(".panel", "width") or "")
        self.assertIn("--pw", final(".panel.wide", "width") or "")
        self.assertIn("--sb-w", final("#app", "grid-template-columns") or "")


if __name__ == "__main__":
    unittest.main()
