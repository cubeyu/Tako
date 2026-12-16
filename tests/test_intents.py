"""The WechatVibe intent spectrum ported into `Sources/brain/intents.py`.

Coarse intents, the social closeness tree and the display mapping are carried over verbatim:
field names, ids and definitions must match the upstream sources. This module also checks the
`true_intent` judge question accepts every coarse intent id.

Run: python -B -m pytest tests/test_intents.py -v
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("TAKO_HOME", tempfile.mkdtemp(prefix="tako-intents-"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "Sources/brain"))

import intents  # noqa: E402
import judge  # noqa: E402

# Hardcoded expectations, taken from the upstream sources on 2026-12-17.
EXPECTED_COARSE_COUNT = 45
EXPECTED_SOCIAL_GROUPS = 8
EXPECTED_SOCIAL_LEAVES = 80
EXPECTED_DISPLAY_GROUPS = 26
EXPECTED_DISPLAY_ALIASES = 529

# Sampled leaf definitions, copied character-for-character from social-intent-source.json.
SAMPLE_DEFINITIONS = {
    "hug": "说话人希望对方主动拥抱自己",
    "hand_hold": "说话人希望对方牵住自己的手",
    "wipe_tears_other": "说话人想帮对方擦去眼泪",
    "hear_apology": "说话人希望对方承认过错并道歉",
    "wish_other": "说话人想用话语祝愿对方顺利",
    "prioritize_me": "说话人希望对方在忙碌时仍优先照顾自己",
    "meet_up": "说话人希望和对方约定线下见面",
    "care_sick": "说话人想在对方生病时照料起居",
    "private_code": "说话人想和对方约定只有彼此懂的称呼",
}

# First and last coarse entries, verbatim from general-intent.ts.
FIRST_COARSE = {"id": "small_talk", "zh": "闲聊", "en": "small talk"}
LAST_COARSE = {"id": "general_exchange", "zh": "一般交流", "en": "general exchange"}


def _upstream_root():
    """Where the unpacked WechatVibe tarball lives, when it is available on this machine."""
    return os.environ.get("WECHATVIBE_SOURCE", "/home/user/tako-work/wv")


class GeneralIntents(unittest.TestCase):
    def test_schema_marker_is_generic_v12(self):
        self.assertEqual(intents.GENERAL_LABEL_SCHEMA, "generic-v12")

    def test_coarse_count_matches_upstream(self):
        # Hardcoded expectation: general-intent.ts INTENTS holds 45 entries.
        self.assertEqual(len(intents.INTENTS), EXPECTED_COARSE_COUNT)

    def test_coarse_entries_keep_upstream_fields(self):
        for entry in intents.INTENTS:
            self.assertEqual(list(entry), ["id", "zh", "en"])
        ids = [entry["id"] for entry in intents.INTENTS]
        self.assertEqual(len(set(ids)), EXPECTED_COARSE_COUNT)

    def test_first_and_last_coarse_entries_are_verbatim(self):
        self.assertEqual(intents.INTENTS[0], FIRST_COARSE)
        self.assertEqual(intents.INTENTS[-1], LAST_COARSE)

    def test_coarse_tree_matches_source_when_present(self):
        source = Path(_upstream_root()) / "electron/laya/general-intent.ts"
        if not source.exists():
            self.skipTest("general-intent.ts not available on this machine")
        import re
        text = source.read_text(encoding="utf-8")
        upstream = [
            {"id": a, "zh": b, "en": c}
            for a, b, c in re.findall(
                r'\{\s*id:\s*"([^"]+)",\s*zh:\s*"([^"]+)",\s*en:\s*"([^"]+)"\s*\}', text)
        ]
        self.assertEqual(intents.INTENTS, upstream)


class SocialTree(unittest.TestCase):
    def test_group_and_leaf_counts(self):
        self.assertEqual(len(intents.SOCIAL_GROUPS), EXPECTED_SOCIAL_GROUPS)
        self.assertEqual(sum(len(group["leaves"]) for group in intents.SOCIAL_GROUPS),
                         EXPECTED_SOCIAL_LEAVES)

    def test_group_and_leaf_field_names_are_preserved(self):
        for group in intents.SOCIAL_GROUPS:
            self.assertEqual(list(group), ["id", "label", "modelLabel", "leaves"])
            for leaf in group["leaves"]:
                self.assertEqual(list(leaf), ["id", "label", "modelLabel", "definition"])
                self.assertTrue(leaf["definition"].strip())

    def test_sampled_leaf_definitions_are_byte_identical(self):
        by_id = {leaf["id"]: leaf for group in intents.SOCIAL_GROUPS for leaf in group["leaves"]}
        for leaf_id, definition in SAMPLE_DEFINITIONS.items():
            self.assertEqual(by_id[leaf_id]["definition"], definition, leaf_id)

    def test_social_tree_matches_source_when_present(self):
        source = Path(_upstream_root()) / "scripts/social-intent-source.json"
        if not source.exists():
            self.skipTest("social-intent-source.json not available on this machine")
        upstream = json.loads(source.read_text(encoding="utf-8"))
        self.assertEqual(intents.SOCIAL_INTENT_VERSION, upstream["version"])
        self.assertEqual(intents.SOCIAL_GROUPS, upstream["groups"])


class DisplayMapping(unittest.TestCase):
    def test_display_counts_and_version(self):
        self.assertEqual(intents.DISPLAY_VERSION, "intent-display-2026-09-24-v3-colloquial")
        self.assertEqual(len(intents.DISPLAY_GROUPS), EXPECTED_DISPLAY_GROUPS)
        self.assertEqual(len(intents.DISPLAY_LEGACY_ALIASES), EXPECTED_DISPLAY_ALIASES)

    def test_display_groups_keep_shape(self):
        for group in intents.DISPLAY_GROUPS.values():
            self.assertEqual(set(group), {"default", "overrides"})
            self.assertIsInstance(group["overrides"], dict)

    def test_display_mapping_matches_source_when_present(self):
        source = Path(_upstream_root()) / "scripts/intent-display-source.json"
        if not source.exists():
            self.skipTest("intent-display-source.json not available on this machine")
        upstream = json.loads(source.read_text(encoding="utf-8"))
        self.assertEqual(intents.DISPLAY_GROUPS, upstream["groups"])
        self.assertEqual(intents.DISPLAY_LEGACY_ALIASES, upstream["legacyAliases"])


class JudgeWiring(unittest.TestCase):
    def test_true_intent_options_cover_every_coarse_id(self):
        question = next(q for q in judge.JUDGE_QUESTIONS if q["id"] == "true_intent")
        coarse_ids = [entry["id"] for entry in intents.INTENTS]
        self.assertEqual(list(question["options"]), coarse_ids)
        for intent_id in coarse_ids:
            self.assertIn(intent_id, question["options"])

    def test_every_coarse_id_has_a_chinese_label(self):
        question = next(q for q in judge.JUDGE_QUESTIONS if q["id"] == "true_intent")
        for option in question["options"]:
            self.assertIn(option, judge.CHOICE_LABELS)

    def test_payload_criteria_match_the_coarse_spectrum(self):
        question = next(q for q in judge.JUDGE_QUESTIONS if q["id"] == "true_intent")
        payload = judge.question_payload(question)
        self.assertEqual(set(payload["criteria"]), {entry["id"] for entry in intents.INTENTS})

    def test_legacy_intent_options_are_retained(self):
        # Old callers and saved answers may still reference the six legacy values.
        self.assertEqual(judge.INTENT_OPTIONS,
                         ("confirm_you_care", "vent_anger", "request_action", "seek_explanation",
                          "casual_chat", "close_topic"))


class StdlibOnly(unittest.TestCase):
    def test_intents_module_has_no_third_party_imports(self):
        source = Path(intents.__file__).read_text(encoding="utf-8")
        imports = [line.strip() for line in source.splitlines() if line.strip().startswith(("import ", "from "))]
        for forbidden in ("pydantic", "requests", "urllib", "httpx", "aiohttp", "provider"):
            self.assertNotIn(forbidden, " ".join(imports))


if __name__ == "__main__":
    unittest.main()
