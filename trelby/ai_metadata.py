# -*- coding: utf-8 -*-
"""Persistent, versioned AI metadata stored beside Trelby scripts."""

import json
import os
import tempfile

import trelby.ai_context as ai_context


METADATA_VERSION = 1


def get_metadata_path(script_path):
    if script_path is None:
        raise ValueError("A saved screenplay path is required for metadata.")

    try:
        path = os.fspath(script_path)
    except TypeError as exc:
        raise ValueError("script_path must be a non-empty path.") from exc

    if not isinstance(path, str) or not path.strip():
        raise ValueError("A saved screenplay path is required for metadata.")

    return os.path.splitext(path)[0] + ".meta.json"


def _empty_metadata():
    return {
        "version": METADATA_VERSION,
        "scenes": {},
        "characters": {},
        "notes": {},
    }


def _validate_metadata(data):
    if not isinstance(data, dict):
        raise ValueError("Metadata must be a JSON object.")
    if type(data.get("version")) is not int or data["version"] != METADATA_VERSION:
        raise ValueError("Metadata has an unsupported or invalid version.")
    for section in ("scenes", "characters", "notes"):
        if not isinstance(data.get(section), dict):
            raise ValueError(
                "Metadata section {!r} must be a JSON object.".format(section)
            )
    return data


def load_metadata(script_path):
    path = get_metadata_path(script_path)
    try:
        with open(path, "r", encoding="utf-8") as metadata_file:
            data = json.load(metadata_file)
    except FileNotFoundError:
        return _empty_metadata()
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(
            "Metadata file {!r} is not valid UTF-8 JSON.".format(path)
        ) from exc

    try:
        return _validate_metadata(data)
    except ValueError as exc:
        raise ValueError(
            "Metadata file {!r} has an invalid structure: {}".format(path, exc)
        ) from exc


def save_metadata(script_path, data):
    path = get_metadata_path(script_path)
    metadata = _validate_metadata(data)
    directory = os.path.dirname(os.path.abspath(path))
    prefix = ".{}.tmp-".format(os.path.basename(path))
    file_descriptor, temporary_path = tempfile.mkstemp(
        prefix=prefix,
        suffix=".json",
        dir=directory,
    )

    try:
        with os.fdopen(file_descriptor, "w", encoding="utf-8", newline="\n") as f:
            json.dump(metadata, f, ensure_ascii=False, indent=2)
            f.write("\n")
        os.replace(temporary_path, path)
    finally:
        if os.path.exists(temporary_path):
            os.unlink(temporary_path)


def _non_empty_key(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("{} must be a non-empty string.".format(label))
    return value.strip()


def _validate_text_field(value, label):
    if value is not None and not isinstance(value, str):
        raise ValueError("{} must be a string.".format(label))


def _update_entry(script_path, section, key, fields):
    metadata = load_metadata(script_path)
    existing = metadata[section].get(key)
    if key in metadata[section] and not isinstance(existing, dict):
        raise ValueError(
            "Metadata entry {!r} in section {!r} must be a JSON object.".format(
                key, section
            )
        )

    entry = dict(existing or {})
    entry.update(fields)
    if fields:
        metadata[section][key] = entry
        save_metadata(script_path, metadata)
    return entry


def update_scene_metadata(script_path, scene_key, summary=None, notes=None):
    scene_key = _non_empty_key(scene_key, "scene_key")
    _validate_text_field(summary, "summary")
    _validate_text_field(notes, "notes")
    fields = {}
    if summary is not None:
        fields["summary"] = summary
    if notes is not None:
        fields["notes"] = notes
    return _update_entry(script_path, "scenes", scene_key, fields)


def update_character_metadata(
    script_path, character_name, bio=None, voice_notes=None, traits=None
):
    if not isinstance(character_name, str) or not character_name.strip():
        raise ValueError("character_name must be a non-empty string.")
    character_key = ai_context._normalize_character_name(character_name)
    if not character_key:
        raise ValueError("character_name must include a character name.")

    _validate_text_field(bio, "bio")
    _validate_text_field(voice_notes, "voice_notes")
    if traits is not None and (
        not isinstance(traits, list)
        or any(not isinstance(trait, str) for trait in traits)
    ):
        raise ValueError("traits must be a list of strings.")

    fields = {}
    if bio is not None:
        fields["bio"] = bio
    if voice_notes is not None:
        fields["voice_notes"] = voice_notes
    if traits is not None:
        fields["traits"] = traits
    return _update_entry(script_path, "characters", character_key, fields)
