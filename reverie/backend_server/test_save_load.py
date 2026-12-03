import datetime
import json
import os
import pickle
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import reverie
import gemini_client
import gemini_usage
from gemini_client import GeminiError
from persona import persona
from persona.cognitive_modules import converse, plan
from persona.memory_structures.scratch import Scratch
from persona.prompt_template import run_gpt_prompt as prompts
from gemini_embeddings import _request_vector, read_store


BACKEND = Path(__file__).resolve().parent
BASE = BACKEND.parents[1] / "environment/frontend_server/storage/base_the_ville_isabella_maria_klaus"
TIMESTAMPS = ("curr_time", "act_start_time", "chatting_end_time")


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


class SaveTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.storage = Path(temp.name) / "storage"
        self.signals = Path(temp.name) / "signals"
        self.storage.mkdir()
        self.signals.mkdir()
        cwd = Path.cwd()
        os.chdir(BACKEND)
        self.addCleanup(os.chdir, cwd)
        shutil.copytree(BASE, self.storage / "seed")
        output = patch("builtins.print")
        self.output = output.start()
        self.addCleanup(output.stop)
        settings = patch.multiple(reverie, fs_storage=str(self.storage),
                                  fs_temp_storage=str(self.signals))
        settings.start()
        self.addCleanup(settings.stop)
        self.server = reverie.ReverieServer("seed", "trial")
        self.trial = self.storage / "trial"
        self.name = next(iter(self.server.personas))

    def test_fin_before_first_step_and_reload(self):
        with patch("builtins.input", return_value="fin") as command:
            self.server.open_server()
        command.assert_called_once()
        loaded = reverie.ReverieServer("trial", "reloaded")
        self.assertEqual(loaded.step, 0)
        self.assertEqual(loaded.curr_time, self.server.curr_time)
        self.assertEqual(loaded.personas_tile, self.server.personas_tile)
        for agent in loaded.personas.values():
            self.assertEqual([getattr(agent.scratch, key) for key in TIMESTAMPS],
                             [None, None, None])

    def test_scratch_timestamps_round_trip_independently(self):
        scratch = self.server.personas[self.name].scratch
        scratch.curr_time = self.server.curr_time
        scratch_file = self.trial / "timestamp-test.json"
        scratch.save(scratch_file)
        self.assertIsNone(read_json(scratch_file)["act_start_time"])
        # Older files may omit the optional timestamps entirely.
        old = read_json(scratch_file)
        del old["act_start_time"]
        del old["chatting_end_time"]
        scratch_file.write_text(json.dumps(old), encoding="utf-8")
        loaded = Scratch(scratch_file)
        self.assertEqual(loaded.curr_time, scratch.curr_time)
        self.assertIsNone(loaded.act_start_time)
        self.assertIsNone(loaded.chatting_end_time)

        scratch.act_start_time = scratch.curr_time - datetime.timedelta(minutes=1)
        scratch.chatting_end_time = scratch.curr_time + datetime.timedelta(minutes=2)
        scratch.save(scratch_file)
        loaded = Scratch(scratch_file)
        for field in TIMESTAMPS:
            self.assertEqual(getattr(loaded, field), getattr(scratch, field))

    def test_api_failure_rolls_back_all_agents_and_maze_then_fin_saves(self):
        env_file = self.trial / "environment/0.json"
        env = read_json(env_file)
        env[self.name]["x"] += 1
        env_file.write_text(json.dumps(env), encoding="utf-8")
        before_personas = pickle.dumps(self.server.personas)
        before_events = [[tile["events"].copy() for tile in row]
                         for row in self.server.maze.tiles]
        before_tiles = self.server.personas_tile.copy()
        before_clock = self.server.curr_time
        visited = []

        def move(agent, maze, people, tile, now):
            visited.append(agent.name)
            agent.scratch.curr_time = now
            agent.s_mem.tree["partial"] = {}
            agent.a_mem.embeddings["partial"] = [0.1]
            people[self.name].scratch.currently = "partial plan"
            if len(visited) == 2:
                # The actual prompt wrapper sees a mocked terminal Gemini failure.
                plan.generate_action_pronunciatio("testing", agent)
            return tile, "", ""

        with patch.object(persona.Persona, "move", move), patch(
            "gemini_client.requests.post"
        ) as post, patch.dict(os.environ, {"GEMINI_API_KEY": "offline-test"}):
            post.return_value.status_code = 429
            post.return_value.headers = {}
            with self.assertRaisesRegex(GeminiError, "HTTP 429"):
                self.server.start_server(1)
            post.assert_called_once()

        self.assertEqual(len(visited), 2)
        self.assertEqual(self.server.step, 0)
        self.assertEqual(self.server.curr_time, before_clock)
        self.assertEqual(self.server.personas_tile, before_tiles)
        self.assertEqual(pickle.dumps(self.server.personas), before_personas)
        self.assertEqual([[tile["events"] for tile in row]
                          for row in self.server.maze.tiles], before_events)
        self.assertEqual(self.server.game_obj_cleanup, {})
        self.assertFalse((self.trial / "movement/0.json").exists())
        with patch("builtins.input", return_value="fin"):
            self.server.open_server()
        reloaded = reverie.ReverieServer("trial", "reloaded")
        self.assertEqual(reloaded.step, 0)
        self.assertNotIn("partial", reloaded.personas[self.name].s_mem.tree)
        self.assertNotIn("partial", reloaded.personas[self.name].a_mem.embeddings)
        self.assertIsNone(reloaded.personas[self.name].scratch.curr_time)

    def test_budget_exhaustion_rolls_back_state_but_retains_attempts(self):
        counter = gemini_usage.GeminiUsage()
        visited = []

        def move(agent, maze, people, tile, now):
            visited.append(agent.name)
            agent.scratch.curr_time = now
            agent.s_mem.tree["partial"] = {}
            gemini_client.gemini_generate("synthetic")
            return tile, "", ""

        environment = {"GEMINI_API_KEY": "offline-test", "GEMINI_GENERATION_STEP_REQUESTS": "1"}
        with patch.object(gemini_usage, "usage", counter), patch.dict(
            os.environ, environment, clear=True
        ), patch.object(persona.Persona, "move", move), patch("gemini_client.requests.post") as post:
            post.return_value.status_code = 200
            post.return_value.json.return_value = {
                "candidates": [{"content": {"parts": [{"text": "OK"}]}}],
            }
            for _ in range(2):
                with self.assertRaisesRegex(GeminiError, "STEP_REQUESTS"):
                    self.server.start_server(1)
            post.assert_called_once()

        self.assertEqual(len(visited), 3)
        self.assertEqual(self.server.step, 0)
        self.assertFalse((self.trial / "movement/0.json").exists())
        self.assertNotIn("partial", self.server.personas[self.name].s_mem.tree)
        self.assertIsNone(self.server.personas[self.name].scratch.curr_time)
        key = ("generation", gemini_client.DEFAULT_MODEL)
        for row in (counter.session[key], counter.steps[("trial", 0)][key]):
            self.assertEqual((row["attempts"], row["successes"], row["blocked"]), (1, 1, 2))

    def test_bed_object_description_returns_fallback_after_malformed_json(self):
        agent = self.server.personas["Isabella Rodriguez"]
        response = Mock(status_code=200)
        response.json.return_value = {"candidates": [{"content": {"parts": [
            {"text": "The bed is being used."}
        ]}}]}
        with patch.dict(os.environ, {"GEMINI_API_KEY": "offline-test"}, clear=True), patch(
            "gemini_client.requests.post", return_value=response
        ) as post:
            self.assertEqual(plan.generate_act_obj_desc("bed", "sleeping", agent), "bed is idle")
        self.assertEqual(post.call_count, 3)
        prompt = post.call_args.kwargs["json"]["contents"][0]["parts"][0]["text"]
        self.assertIn('{"output": "being fixed"}', prompt)
        messages = [str(call.args[0]) for call in self.output.call_args_list if call.args]
        self.assertTrue(any("run_gpt_prompt_act_obj_desc" in message and
                            "validation exhausted" in message for message in messages))
        self.assertFalse(any("The bed is being used." in message for message in messages))

    def test_bed_object_description_propagates_quota_error(self):
        agent = self.server.personas["Isabella Rodriguez"]
        response = Mock(status_code=429, headers={})
        with patch.dict(os.environ, {"GEMINI_API_KEY": "offline-test"}, clear=True), patch(
            "gemini_client.requests.post", return_value=response
        ) as post:
            with self.assertRaisesRegex(GeminiError, "HTTP 429"):
                plan.generate_act_obj_desc("bed", "sleeping", agent)
        post.assert_called_once()

    def test_bed_object_description_accepts_fenced_json(self):
        agent = self.server.personas["Isabella Rodriguez"]
        response = Mock(status_code=200)
        response.json.return_value = {"candidates": [{"content": {"parts": [
            {"text": '```json\n{"output": "being slept in."}\n```'}
        ]}}]}
        with patch.dict(os.environ, {"GEMINI_API_KEY": "offline-test"}, clear=True), patch(
            "gemini_client.requests.post", return_value=response
        ) as post:
            self.assertEqual(plan.generate_act_obj_desc("bed", "sleeping", agent), "being slept in")
        post.assert_called_once()

    def test_hourly_schedule_removes_repeated_prefixes_and_retries_truncation(self):
        agent = self.server.personas["Isabella Rodriguez"]
        agent.scratch.curr_time = self.server.curr_time
        short = Mock(status_code=200)
        short.json.return_value = {"candidates": [{"finishReason": "MAX_TOKENS",
                                                   "content": {"parts": [{"text": "reading a"}]}}]}
        complete = Mock(status_code=200)
        complete.json.return_value = {"candidates": [{"content": {"parts": [{"text": (
            "[Monday February 13 -- 07:00 AM] Activity: Isabella is eating breakfast.\n"
            "[Monday February 13 -- 08:00 AM] Activity: 08:00 AM Activity: "
            "Isabella Rodriguez is reading a book by Dr. Chen before class."
        )}]}}]}
        with patch.dict(os.environ, {"GEMINI_API_KEY": "offline-test"}, clear=True), patch(
            "gemini_client.requests.post", side_effect=[short, complete]
        ) as post, patch("gemini_client.time.sleep"):
            activity, _ = prompts.run_gpt_prompt_generate_hourly_schedule(
                agent, "08:00 AM", [], ["08:00 AM"]
            )
        self.assertEqual(activity, "reading a book by Dr. Chen before class")
        self.assertEqual(post.call_count, 2)
        config = post.call_args.kwargs["json"]["generationConfig"]
        self.assertNotIn("stopSequences", config)
        self.assertEqual(config["maxOutputTokens"], 128)

    def test_complete_three_agent_first_step_with_mocked_http(self):
        activities = iter(["reading", "studying", "cooking", "writing", "walking"] * 30)
        object_attempts = []
        _request_vector.cache_clear()
        self.addCleanup(_request_vector.cache_clear)

        def reply(url, **kwargs):
            payload = kwargs["json"]
            response = Mock(status_code=200)
            if url.endswith(":embedContent"):
                response.json.return_value = {"embedding": {"values": [1.0] + [0.0] * 767}}
                return response
            text = payload["contents"][0]["parts"][0]["text"]
            limit = payload["generationConfig"]["maxOutputTokens"]
            answer = ""
            if "Describe the" in text and 'Example output JSON:' in text and "being fixed" in text:
                object_attempts.append(text)
                answer = "malformed state response"
            elif limit == 5:
                answer = "8"
            elif limit == 128 and "Hourly schedule format:" in text:
                answer = next(activities)
            response.json.return_value = {"candidates": [{"content": {"parts": [{"text": answer}]}}]}
            return response

        before = self.server.curr_time
        with patch.dict(os.environ, {"GEMINI_API_KEY": "offline-test"}, clear=True), patch(
            "gemini_client.requests.post", side_effect=reply
        ), patch("gemini_client.time.sleep"):
            self.server.start_server(1)
        self.assertGreaterEqual(len(object_attempts), 3)
        self.assertTrue(any("about bed's state" in prompt for prompt in object_attempts))
        self.assertEqual(self.server.step, 1)
        self.assertEqual(self.server.curr_time, before + datetime.timedelta(seconds=10))
        movement = read_json(self.trial / "movement/0.json")
        self.assertEqual(set(movement["persona"]), set(self.server.personas))
        for record in movement["persona"].values():
            self.assertEqual(len(record["movement"]), 2)
            self.assertIsInstance(record["description"], str)
        self.assertEqual(movement["meta"]["curr_time"], before.strftime("%B %d, %Y, %H:%M:%S"))
        self.server.save()
        for name, agent in self.server.personas.items():
            self.assertTrue(agent.a_mem.seq_event)
            self.assertTrue(agent.a_mem.seq_thought)
            folder = self.trial / "personas" / name / "bootstrap_memory" / "associative_memory"
            saved_vectors = read_store(folder / "embeddings.json")
            self.assertTrue(saved_vectors)
            self.assertTrue(all(node.embedding_key in saved_vectors for node in agent.a_mem.id_to_node.values()))
        self.assertEqual(read_json(self.trial / "reverie/meta.json")["step"], 1)
        self.assertEqual(reverie.ReverieServer("trial", "reloaded").step, 1)

    def test_chat_summary_does_not_swallow_provider_error(self):
        with patch.object(converse, "run_gpt_prompt_agent_chat_summarize_ideas",
                          side_effect=GeminiError("unavailable")):
            with self.assertRaisesRegex(GeminiError, "unavailable"):
                converse.generate_agent_chat_summarize_ideas(None, None, {}, "")

    def test_save_after_step_can_reload_before_next_browser_frame(self):
        def move(agent, maze, people, tile, now):
            agent.scratch.curr_time = now
            return (tile[0] + 1, tile[1]), "x", "mock move"

        with patch.object(persona.Persona, "move", move):
            self.server.start_server(1)
        self.assertFalse((self.trial / "environment/1.json").exists())
        movement = read_json(self.trial / "movement/0.json")["persona"]
        self.server.save()
        loaded = reverie.ReverieServer("trial", "reloaded")
        self.assertEqual(loaded.step, 1)
        self.assertEqual(loaded.curr_time, self.server.curr_time)
        self.assertEqual(loaded.personas_tile, {
            name: tuple(record["movement"]) for name, record in movement.items()
        })
        movement_path = self.storage / "reloaded/movement/0.json"
        committed = movement_path.read_bytes()
        with patch.object(persona.Persona, "move", side_effect=GeminiError("unavailable")):
            with self.assertRaisesRegex(GeminiError, "unavailable"):
                loaded.start_server(1)
        self.assertEqual(loaded.step, 1)
        self.assertEqual(loaded.curr_time, self.server.curr_time)
        self.assertEqual(movement_path.read_bytes(), committed)
        self.assertFalse((movement_path.parent / "1.json").exists())
        with patch.object(persona.Persona, "move", move):
            loaded.start_server(1)
        self.assertEqual(loaded.step, 2)

    def test_failed_serialization_preserves_previous_checkpoint(self):
        before = self.checkpoint()
        self.server.personas[self.name].scratch.currently = "updated"
        other = list(self.server.personas.values())[1]
        with patch.object(other, "save", side_effect=OSError("disk failure")):
            with self.assertRaisesRegex(OSError, "disk failure"):
                self.server.save()
        self.assertEqual(self.checkpoint(), before)

    def test_failed_publication_restores_previous_checkpoint(self):
        before = self.checkpoint()
        self.server.personas[self.name].scratch.currently = "updated"
        replace = os.replace

        def fail_metadata(source, destination):
            if destination.name == "meta.json":
                raise OSError("metadata locked")
            replace(source, destination)

        with patch("reverie.os.replace", side_effect=fail_metadata):
            with self.assertRaisesRegex(OSError, "metadata locked"):
                self.server.save()
        self.assertEqual(self.checkpoint(), before)

    def checkpoint(self):
        return {p.relative_to(self.trial): p.read_bytes()
                for p in self.trial.rglob("*.json")}


if __name__ == "__main__":
    unittest.main()
