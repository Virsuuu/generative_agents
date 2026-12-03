"""Re-embed a saved simulation into a new directory without editing its source."""
import argparse
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from gemini_client import GeminiError
from gemini_embeddings import EmbeddingError, embed_texts, read_store, write_store


def migrate_simulation(source, destination):
    source = Path(source).resolve(strict=True)
    destination = Path(destination).resolve()
    if destination.exists() or source in destination.parents:
        raise ValueError("Choose a new destination outside the source simulation.")

    with TemporaryDirectory(prefix=".embedding-migration-", dir=destination.parent) as tmp:
        staged = Path(tmp) / "simulation"
        shutil.copytree(source, staged)
        with (staged / "reverie/meta.json").open() as infile:
            names = json.load(infile)["persona_names"]
        if not names or len(set(names)) != len(names):
            raise EmbeddingError("The simulation must list unique persona names.")

        stores = {}
        all_keys = {}
        for name in names:
            if not isinstance(name, str) or name in (".", "..") or any(c in name for c in "/\\:"):
                raise EmbeddingError("Invalid persona name in simulation metadata.")
            memory = staged / "personas" / name / "bootstrap_memory" / "associative_memory"
            path = memory / "embeddings.json"
            original = read_store(path, migration=True)
            with (memory / "nodes.json").open() as infile:
                nodes = json.load(infile)
            keys = dict.fromkeys(original)
            for node in nodes.values():
                key = node.get("embedding_key")
                if not isinstance(key, str):
                    raise EmbeddingError(f"{name}: each memory node must have a text embedding key.")
                keys[key] = None
            stores[path] = keys
            all_keys.update(keys)

        keys = list(all_keys)
        replacements = dict(zip(keys, embed_texts(keys)))
        for path, keys in stores.items():
            write_store(path, {key: replacements[key] for key in keys})

        if destination.exists():
            raise FileExistsError(destination)
        staged.rename(destination)

    return len(replacements)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    try:
        count = migrate_simulation(args.source, args.destination)
    except (OSError, ValueError, KeyError, GeminiError) as exc:
        parser.exit(1, f"Migration failed: {exc}\n")
    print(f"Migrated {count} unique embedding keys into {args.destination}.")


if __name__ == "__main__":
    main()
