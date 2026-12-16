"""Pure portrait-scoring functions migrated from tswawa/WechatVibe (Apache-2.0).

Run: python3 -m pytest tests/test_portrait.py -q

Expected values come from upstream Python tests under WechatVibe `bridge/`
(`test_mbti_axis_visibility.py`, `test_analysis_contracts.py`,
`test_real_backend.py`, `test_api_portrait_statistics.py`) or from the real
function output captured against the migrated implementation.
"""
import pathlib
import sys
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "Sources/brain"))

import portrait  # noqa: E402


def personality_evidence(preferences="ESTJ"):
    """Upstream fixture from bridge/test_real_backend.py."""
    return {axis: {left: .85 if chosen == left else .1,
                   right: .85 if chosen == right else .1,
                   "insufficient": .05}
            for axis, (left, right), chosen in zip(
                ("EI", "SN", "TF", "JP"), (("E", "I"), ("S", "N"), ("T", "F"), ("J", "P")), preferences,
            )}


class MbtiThresholdAndAxisVisibilityTests(unittest.TestCase):
    """Mirrors bridge/test_mbti_axis_visibility.py and the evidence thresholds
    in bridge/test_real_backend.py::test_personality_evidence_validation_and_thresholds."""

    def test_hundred_eligible_messages_required_to_assign_a_type(self):
        evidence = personality_evidence()
        sparse = portrait.infer_mbti([{"personalityEvidence": evidence}] * 99, "v1")
        self.assertEqual(sparse["status"], "insufficient")
        self.assertIsNone(sparse["type"])

        complete = portrait.infer_mbti([{"personalityEvidence": evidence}] * 100, "v1")
        self.assertEqual(complete["type"], "ESTJ")
        self.assertEqual(complete["status"], "estimated")
        self.assertEqual((complete["eligibleMessages"], complete["supportedMessages"]), (100, 100))
        self.assertEqual(complete["axes"]["EI"]["evidenceCount"], 100)
        self.assertAlmostEqual(complete["axes"]["EI"]["leftShare"], .85 / .95)

    def test_one_supported_message_shows_scores_but_no_type(self):
        evidence = {axis: {left: .8, right: .1, "insufficient": .1}
                    for axis, (left, right) in portrait.AXES.items()}
        result = portrait.infer_mbti([{"personalityEvidence": evidence}] +
                                     [{"personalityEvidence": None}] * 99, "test")
        self.assertIsNone(result["type"])
        self.assertEqual(result["status"], "partial")
        for axis in result["axes"].values():
            self.assertEqual(axis["evidenceCount"], 1)
            self.assertIsNone(axis["preference"])
            self.assertAlmostEqual(axis["leftShare"], 8 / 9)
            self.assertAlmostEqual(axis["rightShare"], 1 / 9)

    def test_zero_evidence_or_zero_mass_has_no_manufactured_scores(self):
        for totals in ([0.0, 0.0, 0, 100], [1.0, 1.0, 0, 100],
                       [0.0, 0.0, 1, 99]):
            with self.subTest(totals=totals):
                result = portrait.mbti_from_totals(100, totals[2],
                    {axis: list(totals) for axis in portrait.AXES}, "test")
                self.assertIsNone(result["type"])
                for axis in result["axes"].values():
                    self.assertIsNone(axis["leftShare"])
                    self.assertIsNone(axis["rightShare"])
                    self.assertIsNone(axis["preference"])

    def test_each_axis_displays_only_its_own_evidence(self):
        result = portrait.mbti_from_totals(100, 30, {
            "EI": [.8, .1, 1, 99], "SN": [0.0, 0.0, 0, 100],
            "TF": [3.0, 24.0, 30, 70], "JP": [0.0, 0.0, 0, 100],
        }, "test")
        self.assertAlmostEqual(result["axes"]["EI"]["leftShare"], 8 / 9)
        self.assertAlmostEqual(result["axes"]["TF"]["rightShare"], 8 / 9)
        self.assertIsNone(result["axes"]["EI"]["preference"])
        self.assertEqual(result["axes"]["TF"]["preference"], "F")
        for axis in ("SN", "JP"):
            self.assertIsNone(result["axes"][axis]["leftShare"])
            self.assertIsNone(result["axes"][axis]["rightShare"])
            self.assertIsNone(result["axes"][axis]["preference"])
        self.assertIsNone(result["type"])

    def test_type_still_requires_thirty_supported_messages_on_every_axis(self):
        totals = {axis: [24.0, 3.0, 30, 70] for axis in portrait.AXES}
        for sparse_axis in portrait.AXES:
            with self.subTest(axis=sparse_axis):
                partial = {axis: list(values) for axis, values in totals.items()}
                partial[sparse_axis] = [23.2, 2.9, 29, 71]
                result = portrait.mbti_from_totals(100, 100, partial, "test")
                self.assertIsNone(result["type"])
                self.assertIsNotNone(result["axes"][sparse_axis]["leftShare"])
                self.assertIsNone(result["axes"][sparse_axis]["preference"])
        complete = portrait.mbti_from_totals(100, 100, totals, "test")
        self.assertEqual(complete["type"], "ESTJ")
        self.assertEqual([axis["preference"] for axis in complete["axes"].values()], list("ESTJ"))

    def test_type_still_requires_one_hundred_eligible_messages(self):
        totals = {axis: [24.0, 3.0, 30, 69] for axis in portrait.AXES}
        result = portrait.mbti_from_totals(99, 30, totals, "test")
        self.assertEqual(result["status"], "insufficient")
        self.assertIsNone(result["type"])
        self.assertTrue(all(axis["leftShare"] is not None for axis in result["axes"].values()))

    def test_balanced_scores_are_visible_without_forcing_a_type(self):
        totals = {axis: [15.0, 15.0, 30, 70] for axis in portrait.AXES}
        result = portrait.mbti_from_totals(100, 30, totals, "test")
        self.assertIsNone(result["type"])
        self.assertTrue(all(axis["leftShare"] == .5 and axis["rightShare"] == .5
                            for axis in result["axes"].values()))
        self.assertTrue(all(axis["preference"] is None for axis in result["axes"].values()))

    def test_version_parameter_is_preserved_in_output(self):
        evidence = personality_evidence()
        from_infer = portrait.infer_mbti([{"personalityEvidence": evidence}] * 100, "rules-a")
        self.assertEqual(from_infer["version"], "rules-a")
        from_totals = portrait.mbti_from_totals(100, 100,
            {axis: [24.0, 3.0, 30, 70] for axis in portrait.AXES}, "rules-b")
        self.assertEqual(from_totals["version"], "rules-b")

    def test_personality_evidence_validation(self):
        evidence = personality_evidence()
        self.assertEqual(portrait.validate_personality_evidence(evidence), evidence)
        self.assertIsNone(portrait.validate_personality_evidence(None))
        with self.assertRaises(RuntimeError):
            portrait.validate_personality_evidence({"EI": evidence["EI"]})
        invalid = personality_evidence()
        invalid["SN"]["S"] = -1
        with self.assertRaises(RuntimeError):
            portrait.validate_personality_evidence(invalid)


class AffinityAndMoodTests(unittest.TestCase):
    """Boundary, clamping and monotonicity checks for the recency aggregates."""

    def test_empty_scores_return_none(self):
        self.assertIsNone(portrait.affinity([]))
        self.assertIsNone(portrait.affinity_from_progress(
            {"scoreCount": 0, "scoreSum": 0.0, "scoreWeighted": 0.0}))
        self.assertIsNone(portrait.mood_from_progress({"moodCount": 0, "mood": {}}))

    def test_single_score_is_mapped_to_50_plus_half(self):
        # Single score .5: 50 + 50*.5 + .5 → int 75 (real output).
        self.assertEqual(portrait.affinity([.5]), 75)
        self.assertEqual(portrait.affinity_from_progress(
            {"scoreCount": 1, "scoreSum": .5, "scoreWeighted": 0.0}), 75)

    def test_reference_pair_matches_upstream_backend_test(self):
        # Upstream: bridge/test_real_backend.py::test_affinity_reference_and_stable_identity.
        self.assertEqual(portrait.affinity([1, -1]), 33)

    def test_score_bounds_clamp_to_zero_and_hundred(self):
        self.assertEqual(portrait.affinity([-1] * 5), 0)
        self.assertEqual(portrait.affinity([1] * 5), 100)

    def test_recency_weighting_is_monotone_to_the_later_score(self):
        # Same two scores, later positive outranks earlier positive.
        self.assertEqual(portrait.affinity([.9, .1]), 68)
        self.assertEqual(portrait.affinity([.1, .9]), 82)
        self.assertGreater(portrait.affinity([.1, .9]), portrait.affinity([.9, .1]))

    def test_affinity_matches_recent_window_reference(self):
        # Upstream: bridge/test_real_backend.py compares rebuilt affinity to affinity([.1,.5,.9]).
        self.assertEqual(portrait.affinity([.1, .5, .9]), 79)

    def test_mood_picks_dominant_signal_with_kaomoji(self):
        progress = {"moodCount": 2, "mood": {
            "happy": {"label": "愉快", "sum": .8, "weighted": .8},
            "neutral": {"label": "平静", "sum": .2, "weighted": .2},
        }}
        self.assertEqual(portrait.mood_from_progress(progress), {
            "label": "愉快", "rawLabel": "happy", "kaomoji": "(＾▽＾)",
            "sampleCount": 2, "scope": "analyzed-history"})


class StyleSignalsTests(unittest.TestCase):
    """STYLE_LABELS six dimensions and style-evidence validation."""

    def test_style_labels_cover_the_six_dimensions(self):
        self.assertEqual(set(portrait.STYLE_LABELS), {
            "socialEnergy", "humor", "composure", "initiative", "care", "affection"})
        self.assertEqual(portrait.STYLE_LABELS, {
            "socialEnergy": "表达活力", "humor": "幽默表达", "composure": "情绪平和",
            "initiative": "话题主动", "care": "关怀支持", "affection": "亲近表达"})

    def test_validate_style_evidence_accepts_finite_probabilities(self):
        evidence = {key: .7 for key in portrait.STYLE_LABELS}
        self.assertEqual(portrait.validate_style_evidence(evidence), evidence)
        self.assertIsNone(portrait.validate_style_evidence(None))

    def test_validate_style_evidence_rejects_shape_and_range(self):
        with self.assertRaises(RuntimeError):
            portrait.validate_style_evidence({"EI": .5})
        for bad in ({key: 2 for key in portrait.STYLE_LABELS},
                    {key: True for key in portrait.STYLE_LABELS},
                    {key: float("nan") for key in portrait.STYLE_LABELS}):
            with self.subTest(bad=bad):
                with self.assertRaises(RuntimeError):
                    portrait.validate_style_evidence(bad)

    def test_keywords_from_counts_take_frequent_words_top_six(self):
        counts = portrait.keyword_counts(["安排安排会议", "会议时间地点", "安排一下行程",
                                          "hello world hello"])
        keywords = portrait.keywords_from_counts(counts)
        self.assertLessEqual(len(keywords), 6)
        self.assertTrue(all(item["count"] >= 2 for item in keywords))

    def test_summary_from_aggregate_guards_empty_and_builds_sentence(self):
        self.assertIsNone(portrait.summary_from_aggregate(0, {}, None, []))
        summary = portrait.summary_from_aggregate(
            3, {"交流": 1.0}, {"label": "愉快"}, [{"word": "安排", "count": 3}])
        self.assertTrue(summary.startswith("已分析3条"))
        self.assertIn("情绪信号以愉快为主", summary)


class StateTraitsTests(unittest.TestCase):
    """Empty state and trait aggregation from the persisted statistics state."""

    def test_empty_state_shape(self):
        state = portrait.empty_state()
        self.assertEqual(state["count"], 0)
        self.assertEqual(state["targetCount"], 0)
        self.assertEqual(state["scoreCount"], 0)
        self.assertEqual(state["styleCount"], 0)
        self.assertEqual(state["supported"], 0)
        self.assertEqual(set(state["style"]), set(portrait.STYLE_LABELS))
        self.assertEqual(set(state["axes"]), {"EI", "SN", "TF", "JP"})

    def test_traits_from_state_empty_is_empty_list(self):
        self.assertEqual(portrait.traits_from_state(portrait.empty_state()), [])

    def test_traits_from_state_averages_per_dimension(self):
        state = portrait.empty_state()
        state["styleCount"] = 3
        for key in state["style"]:
            state["style"][key] = 2.1
        traits = portrait.traits_from_state(state)
        self.assertEqual(len(traits), 6)
        self.assertEqual([item["key"] for item in traits], list(portrait.STYLE_LABELS))
        for item in traits:
            self.assertEqual(item["label"], portrait.STYLE_LABELS[item["key"]])
            self.assertEqual(item["val"], 70)
            self.assertEqual(item["sampleCount"], 3)


class PortraitContractTests(unittest.TestCase):
    """API portrait, MBTI basis and v3 evidence ledger validators."""

    def test_empty_api_portrait_passes_its_own_contract(self):
        portrait_value = portrait.empty_api_portrait()
        self.assertTrue(portrait.valid_api_portrait(portrait_value))
        self.assertEqual(portrait_value["mbtiAxes"],
                         {key: None for key in ("EI", "SN", "TF", "JP")})
        self.assertEqual(set(portrait_value["traits"]),
                         {"socialEnergy", "humor", "composure", "initiative", "care", "affection"})

    def test_valid_api_portrait_rejects_unknown_keys(self):
        portrait_value = portrait.empty_api_portrait()
        self.assertFalse(portrait.valid_api_portrait({**portrait_value, "extra": 1}))

    def test_valid_mbti_basis_accepts_bounded_axes(self):
        item = {"status": "supported", "kind": "pattern",
                "reason": "合成行为依据", "evidenceCount": 2}
        basis = {axis: dict(item) for axis in ("EI", "SN", "TF", "JP")}
        self.assertTrue(portrait.valid_mbti_basis(basis))
        for status in ("supported", "insufficient", "unverified"):
            for kind in ("pattern", "self-report", "unspecified"):
                self.assertTrue(portrait.valid_mbti_basis(
                    {**basis, "EI": {**item, "status": status, "kind": kind,
                                     "reason": "", "evidenceCount": 0}}))
        for invalid in (None, {}, {**basis, "extra": item},
                        {axis: item for axis in ("EI", "SN", "TF")}):
            self.assertFalse(portrait.valid_mbti_basis(invalid))
        for replacement in ({"status": "unknown"}, {"kind": "unbounded"}, {"extra": True},
                            {"reason": None}, {"reason": "字" * 161}, {"reason": "不应\n换行"},
                            {"reason": "删除\x7f字符"}, {"evidenceCount": -1},
                            {"evidenceCount": 100001}, {"evidenceCount": True}):
            self.assertFalse(portrait.valid_mbti_basis(
                {**basis, "EI": {**item, **replacement}}))

    def test_valid_portrait_evidence_accepts_empty_v3_ledger(self):
        evidence = portrait.empty_portrait_evidence()
        self.assertEqual(evidence["version"], 3)
        self.assertTrue(portrait.valid_portrait_evidence(evidence))

    def test_valid_portrait_evidence_rejects_legacy_or_malformed_items(self):
        item = {"id": "obs-1", "dimension": "topics", "text": "喜欢提前安排",
                "sources": [{"messageId": "m1", "quote": "提前安排", "time": 1,
                             "speaker": "speaker-1"}]}
        valid = {**portrait.empty_portrait_evidence(), "items": [item]}
        self.assertTrue(portrait.valid_portrait_evidence(valid))
        for invalid in ({"version": 1, "items": [], "legacyPortrait": None},
                        {**valid, "version": 2},
                        {**valid, "unknown": True}, {**valid, "targetCount": True},
                        {**valid, "targetCount": 9007199254740992},
                        {**valid, "items": [{**item, "sources": []}]},
                        {**valid, "items": [{**item, "id": "bad\nvalue"}]},
                        {**valid, "items": [{**item, "dimension": "unknown"}]},
                        {**valid, "items": [{**item, "text": ""}]},
                        {**valid, "items": [item, item]}):
            with self.subTest(invalid=invalid):
                self.assertFalse(portrait.valid_portrait_evidence(invalid))

    def test_synthesis_fingerprint_is_order_and_progress_insensitive(self):
        item = {"id": "a", "dimension": "topics", "text": "合成观察", "sources": [
            {"messageId": "m1", "quote": "合成原文", "time": 1, "speaker": "speaker-1"}]}
        second = {**item, "id": "b"}
        evidence = {**portrait.empty_portrait_evidence(), "items": [item, second], "targetCount": 2}
        fingerprint = portrait.portrait_synthesis_fingerprint
        initial = fingerprint(evidence)
        self.assertEqual(initial, fingerprint({**evidence, "items": [second, item],
                                               "batchCount": 6, "targetCount": 99}))
        for change in ({"targetCount": 100}, {"subjectKind": "group"}, {"items": [item]},
                       {"items": [{**item, "text": "另一观察"}, second]}):
            self.assertNotEqual(initial, fingerprint({**evidence, **change}))
        self.assertEqual(fingerprint({**evidence, "targetCount": 100}),
                         fingerprint({**evidence, "targetCount": 101}))
        self.assertIsNone(fingerprint({"invalid": True}))
        self.assertTrue(portrait.valid_synthesis_fingerprint(initial))


if __name__ == "__main__":
    unittest.main()
