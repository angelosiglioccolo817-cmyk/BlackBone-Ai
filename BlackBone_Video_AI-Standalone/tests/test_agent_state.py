import unittest
from unittest.mock import patch

import agent_api
import app


class AgentStateTests(unittest.TestCase):
    def test_agent_state_omits_unspecified_prompts_and_preserves_set_values(self):
        client = app.app.test_client()
        with patch.dict(agent_api._STATE, {}, clear=True):
            empty_state = client.get("/agent/state").get_json()
            agent_api._STATE.update(prompt="Prompt scelto", negative_prompt="Niente testo")
            agent_api._STATE["steps"] = 20
            updated_state = client.get("/agent/state").get_json()

        self.assertEqual(empty_state, {})
        self.assertEqual(updated_state["prompt"], "Prompt scelto")
        self.assertEqual(updated_state["negative_prompt"], "Niente testo")
        self.assertEqual(updated_state["steps"], 20)


if __name__ == "__main__":
    unittest.main()
