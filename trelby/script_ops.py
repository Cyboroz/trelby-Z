"""
Script operations module for Trelby.

This module provides functionality for coordinating script operations,
especially handling line reordering and alternative data synchronization.
"""

class ScriptCoordinator:
    """
    Coordinates script operations, particularly handling line reordering
    and synchronization of alternative data structures.
    """
    
    def __init__(self, alternatives_data: dict | None = None):
        """
        Initialize the ScriptCoordinator.
        
        Args:
            alternatives_data: Optional dictionary containing alternative data
                              with 'start_line' fields to be synchronized
        """
        self.alternatives_data = alternatives_data
        self.listeners = []
    
    def register_listener(self, listener) -> None:
        """
        Register a listener for script operation events.
        
        Args:
            listener: Object with optional on_lines_reordered and on_undo_redo methods
        """
        self.listeners.append(listener)
    
    def snapshot_line_map(self, lines: list) -> dict[int, int]:
        """
        Create a snapshot mapping of line object IDs to their indices.
        
        Args:
            lines: List of line objects
            
        Returns:
            Dictionary mapping id(line_obj) -> idx for each line in lines
        """
        return {id(line_obj): idx for idx, line_obj in enumerate(lines)}
    
    def build_index_map(self, old_id_to_idx: dict[int, int], new_lines: list) -> dict[int, int]:
        """
        Build a mapping from old indices to new indices for lines that still exist.
        
        Args:
            old_id_to_idx: Mapping of old line object IDs to their old indices
            new_lines: List of current line objects
            
        Returns:
            Dictionary mapping old_idx -> new_idx for lines that still exist
        """
        index_map = {}
        for idx, line_obj in enumerate(new_lines):
            line_id = id(line_obj)
            if line_id in old_id_to_idx:
                old_idx = old_id_to_idx[line_id]
                index_map[old_idx] = idx
        return index_map
    
    def sync_alternatives_indices(self, old_id_to_idx: dict[int, int], new_lines: list, alternatives_data: dict | None = None) -> int:
        """
        Synchronize start_line indices in alternatives_data based on new line positions.
        
        Args:
            old_id_to_idx: Mapping of old line object IDs to their old indices
            new_lines: List of current line objects
            alternatives_data: Optional alternatives data to update
            
        Returns:
            Number of items updated
        """
        # Use self.alternatives_data if alternatives_data is None
        if alternatives_data is None:
            alternatives_data = self.alternatives_data
            
        if alternatives_data is None:
            return 0
            
        updated_count = 0
        
        # Process each item in alternatives_data
        for item in alternatives_data.get('items', []):
            if 'start_line' in item:
                # Get the old index from the item
                old_start_line = item['start_line']
                
                # Find the corresponding line object and get its new index
                # The problem was in the logic - we need to find the line object
                # that had the old_start_line index in the old_id_to_idx mapping
                for idx, line_obj in enumerate(new_lines):
                    if id(line_obj) == old_id_to_idx.get(old_start_line, -1):
                        # Update the start_line to the new index
                        item['start_line'] = idx
                        updated_count += 1
                        break
                        
        return updated_count
    
    def move_scene_with_sync(self, lines: list, reorder_fn, alternatives_data: dict | None = None) -> dict[int, int]:
        """
        Move a scene and synchronize alternative data.
        
        Args:
            lines: List of line objects
            reorder_fn: Function to perform the reordering operation
            alternatives_data: Optional alternatives data to synchronize
            
        Returns:
            Dictionary mapping old indices to new indices
        """
        # Step 1: Snapshot current line map
        old_map = self.snapshot_line_map(lines)
        
        # Step 2: Execute the reorder function
        reorder_fn()
        
        # Step 3: Build index map
        index_map = self.build_index_map(old_map, lines)
        
        # Step 4: Update start_line in alternatives_data
        self.sync_alternatives_indices(old_map, lines, alternatives_data)
        
        # Step 5: Notify listeners about reordered lines
        for listener in self.listeners:
            if hasattr(listener, 'on_lines_reordered'):
                listener.on_lines_reordered(index_map)
        
        # Step 6: Return the index map
        return index_map
    
    def realign_after_undo_redo(self, lines: list, realign_fn=None, alternatives_data: dict | None = None) -> None:
        """
        Realign after undo/redo operations.
        
        Args:
            lines: List of line objects
            realign_fn: Optional function to perform realignment
            alternatives_data: Optional alternatives data to consider
        """
        # If realign_fn is provided, call it
        if realign_fn:
            realign_fn(lines, alternatives_data)
        
        # Notify listeners about undo/redo
        for listener in self.listeners:
            if hasattr(listener, 'on_undo_redo'):
                listener.on_undo_redo(lines)