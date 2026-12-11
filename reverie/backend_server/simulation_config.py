import os
from pathlib import Path

frontend = Path(__file__).resolve().parents[2] / "environment" / "frontend_server"
maze_assets_loc = str(frontend / "static_dirs" / "assets")
env_matrix = f"{maze_assets_loc}/the_ville/matrix"
env_visuals = f"{maze_assets_loc}/the_ville/visuals"
fs_storage = str(frontend / "storage")
fs_temp_storage = str(frontend / "temp_storage")
collision_block_id = "32125"
debug = os.getenv("REVERIE_DEBUG") == "1"
openai_api_key = None

try:
  from utils import *
except ModuleNotFoundError as error:
  if error.name != "utils":
    raise

nanogpt_api_key = os.getenv("NANOGPT_API_KEY")
nanogpt_model = "openai/gpt-6-luna"
