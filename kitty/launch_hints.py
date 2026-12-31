"""Launch the native picker behind its source until the first frame is ready."""

from kittens.tui.handler import result_handler
from kitty.tabs import SpecialWindow
from kitty.utils import which


def main(args):
    pass


@result_handler(no_ui=True)
def handle_result(args, answer, target_window_id, boss):
    source = boss.window_id_map.get(target_window_id)
    tab = source.tabref() if source is not None else None
    if tab is None:
        return

    mode, = args[1:]
    title = {"url": "Choose URL", "hyperlink": "Choose text", "hyperlink-copy": "Copy hint"}[mode]
    helper = which("hint-native")
    if helper is None:
        boss.show_error(title, "hint-native is missing. Run make kitty-native-hints.")
        return

    env, snapshot = boss.process_stdin_source(source, "@ansi_screen_wrap")
    if not snapshot:
        return

    tab.new_special_window(
        SpecialWindow(
            [helper, mode, str(source.id)],
            stdin=snapshot,
            override_title=title,
            overlay_for=source.id,
            overlay_behind=True,
            env=env,
        ),
        copy_colors_from=source,
    )
