import copy
import datetime
import json
import os
import shutil
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

import gemini_embeddings as embeddings
from gemini_client import GeminiError
import reverie
import requests
from migrate_embeddings import migrate_simulation
from persona.cognitive_modules.retrieve import cos_sim, extract_relevance, new_retrieve
from persona.memory_structures.associative_memory import AssociativeMemory
from persona.prompt_template.gpt_structure import get_embedding


BACKEND = Path(__file__).resolve().parent
BASE = BACKEND.parents[1] / "environment/frontend_server/storage/base_the_ville_isabella_maria_klaus"
RELATED = "Isabella prepares coffee"
UNRELATED = "Klaus visits the library"
QUERY = "brewing espresso"


def unit_vector(index=0, dimensions=embeddings.DEFAULT_DIMENSIONS):
    vector = [0.0] * dimensions
    vector[index] = 1.0
    return vector


def response(vector=None, status=200, headers=None):
    reply = Mock(status_code=status, headers=headers or {})
    payload = {"embedding": {"values": vector}} if vector is not None else {}
    reply.json.return_value = payload
    return reply


def mock_post(url, **kwargs):
    request = kwargs["json"]
    text = request["content"]["parts"][0]["text"]
    return response(unit_vector(int(text.endswith(UNRELATED)), request["outputDimensionality"]))


class MockEmbeddingRequests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"GEMINI_API_KEY": "offline-test"}, clear=True)
        env.start()
        self.addCleanup(env.stop)
        embeddings._request_vector.cache_clear()
        self.addCleanup(embeddings._request_vector.cache_clear)
        transport = patch("gemini_client.requests.post", side_effect=mock_post)
        self.post = transport.start()
        self.addCleanup(transport.stop)


def files(path):
    return {p.relative_to(path): p.read_bytes() for p in path.rglob("*") if p.is_file()}


def fill_legacy_memory(simulation):
    for index, folder in enumerate(sorted((simulation / "personas").iterdir())):
        memory = folder / "bootstrap_memory" / "associative_memory"
        nodes = {}
        embeddings = {}
        if index < 2:
            for number, (text, kind, filling) in enumerate(
                [(RELATED, "event", []), (UNRELATED, "thought", ["node_1"])], start=1
            ):
                nodes[f"node_{number}"] = {
                    "node_count": number, "type_count": 1, "type": kind, "depth": number - 1,
                    "created": "2023-02-13 00:00:00", "expiration": "2023-02-14 00:00:00",
                    "subject": folder.name, "predicate": "remembers", "object": text,
                    "description": text + " (original description)",
                    "embedding_key": text, "poignancy": 5, "keywords": ["fixture"],
                    "filling": filling,
                }
                embeddings[text] = [0.1] * 1536
        (memory / "nodes.json").write_text(json.dumps(nodes), encoding="utf-8")
        (memory / "embeddings.json").write_text(json.dumps(embeddings), encoding="utf-8")


class GeminiEmbeddingTests(MockEmbeddingRequests):
    def test_payload_cache_role_and_preprocessing(self):
        self.assertEqual(get_embedding(" coffee\r\nshop "), unit_vector())
        cached = get_embedding("coffee shop")
        cached[0] = 0.0
        self.assertEqual(get_embedding("coffee shop"), unit_vector())
        self.post.assert_called_once()
        args, kwargs = self.post.call_args
        self.assertTrue(args[0].endswith("/gemini-embedding-2:embedContent"))
        self.assertEqual(kwargs["headers"], {"x-goog-api-key": "offline-test"})
        self.assertEqual(kwargs["timeout"], (5, 30))
        self.assertFalse(kwargs["allow_redirects"])
        self.assertEqual(kwargs["json"], {
            "model": "models/gemini-embedding-2",
            "outputDimensionality": 768,
            "content": {"parts": [{"text": "title: none | text: coffee shop"}]},
        })
        get_embedding("coffee shop", role="query")
        parts = self.post.call_args.kwargs["json"]["content"]["parts"]
        self.assertEqual(parts, [{"text": "task: search result | query: coffee shop"}])
        self.assertEqual(self.post.call_count, 2)

    def test_alternative_model_config_and_normalization(self):
        env = {"GEMINI_EMBEDDING_MODEL": "models/gemini-embedding-001",
               "GEMINI_EMBEDDING_DIMENSIONS": "128"}
        self.post.side_effect = None
        self.post.return_value = response([2.0] + [0.0] * 127)
        with patch.dict(os.environ, env):
            self.assertEqual(get_embedding("", role="query"), unit_vector(dimensions=128))
        args, kwargs = self.post.call_args
        self.assertTrue(args[0].endswith("/gemini-embedding-001:embedContent"))
        self.assertEqual(kwargs["json"]["taskType"], "RETRIEVAL_QUERY")
        self.assertEqual(kwargs["json"]["content"]["parts"], [{"text": "this is blank"}])

    def test_invalid_configuration_and_stored_vectors(self):
        for vector in ([0.1], [float("nan")] * 768, [float("inf")] * 768,
                       [0.0] * 768, [True] * 768, [0.5] * 768):
            with self.subTest(first=vector[0]):
                with self.assertRaises(embeddings.EmbeddingError):
                    embeddings.validate_vector(vector)
        with self.assertRaisesRegex(embeddings.EmbeddingError, "differs"):
            get_embedding("coffee", model="text-embedding-ada-002")
        with patch.dict(os.environ, {"GEMINI_EMBEDDING_DIMENSIONS": "127"}):
            with self.assertRaisesRegex(embeddings.EmbeddingError, "128 to 3072"):
                get_embedding("coffee")
        with self.assertRaisesRegex(embeddings.EmbeddingError, "equal dimensions"):
            cos_sim([1.0], [1.0, 0.0])
        self.post.assert_not_called()

    def test_bad_response_is_not_cached(self):
        self.post.side_effect = [response([1.0]), response(unit_vector())]
        with self.assertRaisesRegex(embeddings.EmbeddingError, "768-dimensional"):
            get_embedding("repeat")
        self.assertEqual(get_embedding("repeat"), unit_vector())
        self.assertEqual(self.post.call_count, 2)

    def test_embedding_quota_has_bounded_retries(self):
        retry = response(status=429, headers={"Retry-After": "4"})
        self.post.side_effect = [retry, retry, retry]
        with patch("gemini_client.time.sleep") as sleep:
            with self.assertRaisesRegex(GeminiError, "embedding quota.*429"):
                get_embedding("quota")
        self.assertEqual(self.post.call_count, 3)
        self.assertEqual([call.args for call in sleep.call_args_list], [(4,), (4,)])

    def test_timeout_does_not_repeat_or_print_credentials(self):
        self.post.side_effect = requests.ReadTimeout("offline-test")
        with self.assertRaisesRegex(GeminiError, "timed out") as exc:
            get_embedding("timeout")
        self.assertNotIn("offline-test", str(exc.exception))
        self.post.assert_called_once()


class EmbeddingIntegrationTests(MockEmbeddingRequests):
    def setUp(self):
        super().setUp()
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        cwd = Path.cwd()
        os.chdir(BACKEND)
        self.addCleanup(os.chdir, cwd)
        (self.root / "signals").mkdir()
        settings = patch.multiple(reverie, fs_storage=str(self.root),
                                  fs_temp_storage=str(self.root / "signals"))
        settings.start()
        self.addCleanup(settings.stop)
        self.source = self.root / "seed"
        shutil.copytree(BASE, self.source)

    def test_fresh_fork_can_write_reload_and_rank_memories(self):
        fork = reverie.ReverieServer("seed", "fresh")
        self.assertEqual(len(fork.personas), 3)
        agent = next(iter(fork.personas.values()))
        self.assertEqual(new_retrieve(agent, [QUERY]), {QUERY: []})
        self.post.assert_not_called()
        for text in (UNRELATED, RELATED):
            agent.a_mem.add_event(
                datetime.datetime(2023, 2, 13), None, agent.name, "remembers", text,
                text, {"fixture"}, 5, (text, get_embedding(text)), [],
            )
        fork.save()
        reopened = reverie.ReverieServer("fresh", "reopened")
        agent = reopened.personas[agent.name]
        self.assertEqual(new_retrieve(agent, [QUERY], n_count=1)[QUERY][0].embedding_key, RELATED)
        stored = next((self.root / "reopened").rglob("embeddings.json"))
        self.assertEqual(json.loads(stored.read_text(encoding="utf-8"))["config"], embeddings.embedding_config())

    def test_rejects_tagged_mismatch_and_untagged_vectors(self):
        fill_legacy_memory(self.source)
        path = sorted(self.source.rglob("embeddings.json"))[0]
        with self.assertRaisesRegex(embeddings.EmbeddingError, "untagged legacy"):
            AssociativeMemory(str(path.parent))
        embeddings.write_store(path, {RELATED: unit_vector(), UNRELATED: unit_vector(1)})
        store = json.loads(path.read_text(encoding="utf-8"))
        wrong = copy.deepcopy(store)
        wrong["config"]["model"] = "gemini-embedding-001"
        path.write_text(json.dumps(wrong), encoding="utf-8")
        with self.assertRaisesRegex(embeddings.EmbeddingError, "incompatible embedding configuration"):
            AssociativeMemory(str(path.parent))
        store["vectors"][RELATED] = [0.1]
        path.write_text(json.dumps(store), encoding="utf-8")
        with self.assertRaisesRegex(embeddings.EmbeddingError, "invalid vector"):
            AssociativeMemory(str(path.parent))

    def test_migration_preserves_nodes_and_source_and_deduplicates(self):
        fill_legacy_memory(self.source)
        before = files(self.source)
        destination = self.root / "migrated"
        self.assertEqual(migrate_simulation(self.source, destination), 2)
        self.assertEqual(files(self.source), before)
        after = files(destination)
        self.assertEqual(set(after), set(before))
        for path, content in before.items():
            if path.name != "embeddings.json":
                self.assertEqual(after[path], content)
        self.assertEqual(self.post.call_count, 2)
        loaded = reverie.ReverieServer("migrated", "reopened")
        agent = next(agent for agent in loaded.personas.values() if agent.a_mem.seq_event)
        nodes = agent.a_mem.seq_event + agent.a_mem.seq_thought
        scores = extract_relevance(agent, nodes, QUERY)
        self.assertGreater(scores["node_1"], scores["node_2"])
        self.assertEqual(agent.a_mem.id_to_node["node_2"].filling, ["node_1"])
        self.assertEqual(agent.a_mem.id_to_node["node_1"].description,
                         RELATED + " (original description)")
        with self.assertRaisesRegex(ValueError, "new destination"):
            migrate_simulation(self.source, destination)

    def test_embedding_failure_rolls_back_agent_state_and_movement(self):
        fork = reverie.ReverieServer("seed", "fresh")
        first_name = next(iter(fork.personas))
        old_time = fork.curr_time
        visited = []

        def move(agent, maze, people, tile, now):
            visited.append(agent.name)
            agent.scratch.curr_time = now
            agent.s_mem.tree["partial"] = {}
            vector = get_embedding(agent.name)
            agent.a_mem.add_event(now, None, agent.name, "remembers", "test",
                                  agent.name, set(), 5, (agent.name, vector), [])
            return tile, "", ""

        self.post.side_effect = [response(unit_vector()), response(status=429)]
        with patch("reverie.Persona.move", move):
            with self.assertRaisesRegex(GeminiError, "embedding quota.*429"):
                fork.start_server(1)
        self.assertEqual(len(visited), 2)
        self.assertEqual(self.post.call_count, 2)
        self.assertEqual(fork.step, 0)
        self.assertEqual(fork.curr_time, old_time)
        self.assertFalse((self.root / "fresh/movement/0.json").exists())
        first = fork.personas[first_name]
        self.assertIsNone(first.scratch.curr_time)
        self.assertNotIn("partial", first.s_mem.tree)
        self.assertEqual(first.a_mem.embeddings, {})
        fork.save()
        reopened = reverie.ReverieServer("fresh", "reopened")
        self.assertEqual(reopened.step, 0)
        self.assertEqual(reopened.personas[first_name].a_mem.embeddings, {})

    def test_invalid_migration_does_not_publish(self):
        fill_legacy_memory(self.source)
        before = files(self.source)
        self.post.side_effect = [response(unit_vector()), response([0.0] * 768)]
        destination = self.root / "migrated"
        with self.assertRaisesRegex(embeddings.EmbeddingError, "nonzero norm"):
            migrate_simulation(self.source, destination)
        self.assertFalse(destination.exists())
        self.assertEqual(files(self.source), before)


if __name__ == "__main__":
    unittest.main()
