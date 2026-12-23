import unittest
import purpose_ai

class PurposeDraftTests(unittest.TestCase):
    def test_draft_starts_pending_and_has_goals(self):
        draft = purpose_ai.draft_agent({
            "name": "Study Helper",
            "purpose": "Help students understand mathematics"
        })
        self.assertEqual(draft["status"], "pending_approval")
        self.assertTrue(draft["mission"])
        self.assertGreaterEqual(len(draft["goals"]), 1)
        self.assertGreaterEqual(len(draft["metrics"]), 1)

    def test_missing_purpose_rejected(self):
        with self.assertRaises(ValueError):
            purpose_ai.draft_agent({"name": "No purpose"})

if __name__ == "__main__":
    unittest.main()
