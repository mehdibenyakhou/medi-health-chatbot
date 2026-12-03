"""Run with:  python -m unittest discover -s tests"""
import os
import sys
import unittest

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import engine  # noqa: E402
from engine import Answers  # noqa: E402


def interview(condition: str, opening: str) -> tuple[str, int]:
    """Play a patient who has `condition` and answers from its typical profile."""
    c = engine.CONDITIONS.index(condition)
    ans = Answers(yes=[opening])
    asked = 0
    while True:
        step = engine.next_step(ans, days=3, questions_asked=asked)
        if step["done"]:
            return step["ranking"][0]["name"], asked
        q = step["question"]["id"]
        (ans.yes if engine._P[c, engine._INDEX[q]] > 0.5 else ans.no).append(q)
        asked += 1


class EngineTest(unittest.TestCase):
    def test_full_symptom_lists_are_classified_well(self):
        self.assertGreaterEqual(engine.ACCURACY, 0.95)

    def test_interview_finds_the_condition(self):
        correct, lengths = 0, []
        for c, name in enumerate(engine.CONDITIONS):
            opening = engine.SYMPTOMS[int(np.argmax(engine._P[c]))]
            guess, asked = interview(name, opening)
            correct += guess == name
            lengths.append(asked)
        self.assertGreaterEqual(correct / len(engine.CONDITIONS), 0.9)
        self.assertLessEqual(max(lengths), engine.MAX_QUESTIONS)

    def test_unanswered_symptoms_do_not_change_probabilities(self):
        prior = engine.posterior(Answers())
        expected = np.exp(engine._LOG_PRIOR) / np.exp(engine._LOG_PRIOR).sum()
        np.testing.assert_allclose(prior, expected)

    def test_questions_are_never_repeated(self):
        ans = Answers(yes=["itching"], no=["skin_rash"], unsure=["vomiting"])
        self.assertNotIn(engine.best_question(ans), ans.asked)

    def test_red_flag_marks_result_urgent(self):
        r = engine.result(Answers(yes=["chest_pain", "cough"]), days=1)
        self.assertEqual(r["level"], "urgent")
        self.assertEqual([f["id"] for f in r["red_flags"]], ["chest_pain"])

    def test_care_level_never_sends_a_serious_condition_home(self):
        self.assertEqual(engine.care_level(["Common Cold"], False, False), "home")
        self.assertEqual(engine.care_level(["Common Cold", "Pneumonia"], False, False), "doctor")
        self.assertEqual(engine.care_level(["Common Cold"], False, True), "doctor")
        self.assertEqual(engine.care_level(["GERD", "Heart attack"], False, False), "urgent")
        self.assertEqual(engine.care_level(["Common Cold"], True, False), "urgent")

    def test_condition_lists_use_real_condition_names(self):
        known = set(engine.CONDITIONS)
        self.assertLessEqual(engine.EMERGENCY_CONDITIONS, known)
        self.assertLessEqual(engine.SELF_CARE_CONDITIONS, known)

    def test_every_condition_has_four_precautions_without_risky_advice(self):
        risky = ("papaya", "radioactive", "massage", "use antibiotics", "chew", "salt baths", "stop taking drug")
        for name in engine.CONDITIONS:
            steps = engine.PRECAUTIONS[name]
            self.assertEqual(len(steps), 4, name)
            for step in steps:
                self.assertFalse(any(r in step.lower() for r in risky), f"{name}: {step}")

    def test_emergency_conditions_say_to_call_emergency_services(self):
        for name in engine.EMERGENCY_CONDITIONS:
            self.assertIn("emergency services", engine.PRECAUTIONS[name][0].lower())

    def test_parse_drops_unknown_and_conflicting_answers(self):
        a = Answers.parse({"yes": ["itching", "itching", "made_up"], "no": ["itching", "cough"], "unsure": ["cough"]})
        self.assertEqual((a.yes, a.no, a.unsure), (["itching"], ["cough"], []))
        with self.assertRaises(ValueError):
            Answers.parse({"yes": "itching"})

    def test_search_skips_already_chosen(self):
        ids = [s["id"] for s in engine.search("itch", exclude=["itching"])]
        self.assertEqual(ids, ["internal_itching"])


if __name__ == "__main__":
    unittest.main()
