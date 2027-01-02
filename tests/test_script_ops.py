"""
Tests for script_ops module.
"""

import pytest
from trelby.script_ops import ScriptCoordinator


class FakeLine:
    """Fake line class for testing purposes."""
    def __init__(self, content=""):
        self.content = content


class FakeListener:
    """Fake listener for testing events."""
    def __init__(self):
        self.reordered_calls = []
        self.undo_redo_calls = []
    
    def on_lines_reordered(self, index_map):
        self.reordered_calls.append(index_map)
    
    def on_undo_redo(self, lines):
        self.undo_redo_calls.append(lines)


def test_snapshot_line_map():
    """Test snapshot_line_map method."""
    lines = [FakeLine("Line 1"), FakeLine("Line 2"), FakeLine("Line 3")]
    coordinator = ScriptCoordinator()
    
    result = coordinator.snapshot_line_map(lines)
    
    expected = {
        id(lines[0]): 0,
        id(lines[1]): 1,
        id(lines[2]): 2
    }
    
    assert result == expected


def test_build_index_map():
    """Test build_index_map method."""
    # Create lines first
    lines = [FakeLine("Line 1"), FakeLine("Line 2"), FakeLine("Line 3")]
    
    # Build old_id_to_idx from the same objects
    old_id_to_idx = {
        id(lines[0]): 0,
        id(lines[1]): 1,
        id(lines[2]): 2
    }
    
    # Create new_lines with same objects but reordered
    new_lines = [lines[1], lines[0], lines[2]]
    
    coordinator = ScriptCoordinator()
    result = coordinator.build_index_map(old_id_to_idx, new_lines)
    
    expected = {0: 1, 1: 0, 2: 2}
    
    assert result == expected


def test_move_scene_with_sync():
    """Test move_scene_with_sync method."""
    # Create test data
    lines = [FakeLine("Line 1"), FakeLine("Line 2"), FakeLine("Line 3")]
    
    # Create alternatives data
    alternatives_data = {
        'items': [
            {'start_line': 0, 'name': 'Item 1'},
            {'start_line': 1, 'name': 'Item 2'},
        ]
    }
    
    # Create listener
    listener = FakeListener()
    
    # Create coordinator
    coordinator = ScriptCoordinator(alternatives_data)
    coordinator.register_listener(listener)
    
    # Define reorder function that swaps first two lines
    def reorder_fn():
        lines[0], lines[1] = lines[1], lines[0]
    
    # Move scene with synchronization
    result = coordinator.move_scene_with_sync(lines, reorder_fn, alternatives_data)
    
    # Check result map - include all indices including the unchanged one
    expected_map = {0: 1, 1: 0, 2: 2}
    assert result == expected_map
    assert alternatives_data["items"][0]["start_line"] == 1
    assert alternatives_data["items"][1]["start_line"] == 0
    
    # Check that listener was notified
    assert len(listener.reordered_calls) == 1
    assert listener.reordered_calls[0] == expected_map


def test_realign_after_undo_redo():
    """Test realign_after_undo_redo method."""
    lines = [FakeLine("Line 1"), FakeLine("Line 2"), FakeLine("Line 3")]
    
    # Create alternatives data
    alternatives_data = {'items': [{'start_line': 0, 'name': 'Item 1'}]}
    
    # Create listener
    listener = FakeListener()
    
    # Create coordinator
    coordinator = ScriptCoordinator(alternatives_data)
    coordinator.register_listener(listener)
    
    # Define realign function
    def realign_fn(lines, data):
        # Simulate some realignment logic
        pass
    
    # Call realign_after_undo_redo
    coordinator.realign_after_undo_redo(lines, realign_fn, alternatives_data)
    
    # Check that listener was notified
    assert len(listener.undo_redo_calls) == 1
    assert listener.undo_redo_calls[0] == lines


def test_sync_alternatives_indices():
    """Test sync_alternatives_indices method."""
    # Create test lines
    lines = [FakeLine("Line 1"), FakeLine("Line 2"), FakeLine("Line 3")]
    
    # Create old ID to index mapping - this represents the original state
    old_id_to_idx = {
        id(lines[0]): 0,
        id(lines[1]): 1,
        id(lines[2]): 2
    }
    
    # Create alternatives data - these items point to lines 0 and 1 originally
    alternatives_data = {
        'items': [
            {'start_line': 0, 'name': 'Item 1'},
            {'start_line': 1, 'name': 'Item 2'},
        ]
    }
    
    coordinator = ScriptCoordinator(alternatives_data)
    
    # Use the same lines (no reordering) to test that no update is needed
    # This test specifically tests the case where we expect updated_count == 0
    # because the lines didn't change their position
    updated_count = coordinator.sync_alternatives_indices(old_id_to_idx, lines)
    
    # No items should be updated since no reordering occurred
    assert updated_count == 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])