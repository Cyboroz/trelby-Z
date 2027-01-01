import trelby.undo as undo
from trelby.toolpanels.scene_data import (
    extract_scenes,
    reorder_scene_blocks,
)


class SceneReorderUndo(undo.FullCopy):
    def __init__(self, screenplay, restore_scene_links):
        undo.FullCopy.__init__(self, screenplay)
        self.document = screenplay
        self.restore_scene_links = restore_scene_links
        self.scene_link_changes = {}

    def undo(self, screenplay):
        undo.FullCopy.undo(self, screenplay)
        screenplay.clearMark()
        screenplay.clearAutoComp()
        screenplay.validatePos()
        screenplay.markChanged()
        screenplay.paginate()
        if self.scene_link_changes and self.restore_scene_links:
            self.restore_scene_links(
                self.document, self.scene_link_changes, True
            )

    def redo(self, screenplay):
        undo.FullCopy.redo(self, screenplay)
        screenplay.clearMark()
        screenplay.clearAutoComp()
        screenplay.validatePos()
        screenplay.markChanged()
        screenplay.paginate()
        if self.scene_link_changes and self.restore_scene_links:
            self.restore_scene_links(
                self.document, self.scene_link_changes, False
            )


def reorder_script_scene(
    screenplay,
    source_index,
    insertion_slot,
    scene_type,
    element_end,
    on_scenes_reordered=None,
    restore_scene_links=None,
):
    scenes_before = extract_scenes(screenplay.lines, scene_type, element_end)
    result = reorder_scene_blocks(
        screenplay.lines,
        scene_type,
        element_end,
        source_index,
        insertion_slot,
    )
    if result is None:
        return None

    undo_action = SceneReorderUndo(screenplay, restore_scene_links)
    if on_scenes_reordered:
        undo_action.scene_link_changes = on_scenes_reordered(
            screenplay,
            result.old_to_new_scene_index,
            scenes_before,
        )

    screenplay.lines[:] = result.lines
    moved_scene_number = result.old_to_new_scene_index[source_index + 1]
    scenes_after = extract_scenes(screenplay.lines, scene_type, element_end)
    screenplay.line = scenes_after[moved_scene_number - 1].line
    screenplay.column = 0
    screenplay.clearMark()
    screenplay.clearAutoComp()
    screenplay.validatePos()
    screenplay.markChanged()

    undo_action.setAfter(screenplay)
    screenplay.addUndo(undo_action)
    screenplay.paginate()
    return result
