

# Generative Agents: Interactive Simulacra of Human Behavior 

<p align="center" width="100%">
<img src="cover.png" alt="Smallville" style="width: 80%; min-width: 300px; display: block; margin: auto;">
</p>

This repository accompanies our research paper titled "[Generative Agents: Interactive Simulacra of Human Behavior](https://arxiv.org/abs/2304.03442)." It contains our core simulation module for  generative agents—computational agents that simulate believable human behaviors—and their game environment. Below, we document the steps for setting up the simulation environment on your local machine and for replaying the simulation as a demo animation.

## <img src="https://joonsungpark.s3.amazonaws.com:443/static/assets/characters/profile/Isabella_Rodriguez.png" alt="Generative Isabella">   Setting Up the Environment 
To set up your environment, create a local `utils.py` file for simulation settings and install the dependencies.

### Step 1. Generate Utils File
In the `reverie/backend_server` folder (where `reverie.py` is located), create a new file titled `utils.py` and copy and paste the content below into the file:
```
# Put your name
key_owner = "<Name>"

maze_assets_loc = "../../environment/frontend_server/static_dirs/assets"
env_matrix = f"{maze_assets_loc}/the_ville/matrix"
env_visuals = f"{maze_assets_loc}/the_ville/visuals"

fs_storage = "../../environment/frontend_server/storage"
fs_temp_storage = "../../environment/frontend_server/temp_storage"

collision_block_id = "32125"

# Verbose 
debug = True
```
Replace `<Name>` with your name. Text generation reads `GEMINI_API_KEY` from the process environment and defaults to `gemini-3.5-flash-lite`. Set `GEMINI_MODEL` to select another model. Memory embeddings use the same Gemini API key.
 
### Step 2. Install dependencies on another Windows computer

From the checkout root, use Python 3.9 (tested with 3.9.12).

```powershell
py -3.9 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Create the local `utils.py` from Step 1 and set `GEMINI_API_KEY` in your PowerShell session before running live. The virtual environment and locally generated simulation runs are excluded from Git. Transfer any saved run you want to resume separately.

### Step 3. Configure Gemini memory embeddings

The backend uses the existing `requests` dependency. The defaults are `gemini-embedding-2` and 768 dimensions. To set them explicitly in PowerShell, use:

```powershell
$env:GEMINI_EMBEDDING_MODEL = "gemini-embedding-2"
$env:GEMINI_EMBEDDING_DIMENSIONS = "768"
```

The stable model supports 128 through 3072 dimensions. Google recommends 768, 1536, or 3072. Use 768 for Smallville to reduce response size, memory, and cosine-similarity work. The embedding model is independent of `GEMINI_MODEL`, which controls text generation. The older `gemini-embedding-001` is also supported and defines a separate vector space.

Google lists standard Embedding 2 text requests as free on the Free tier and $0.20 per million input tokens on the paid tier. Confirm the selected project's billing tier, model access, and active RPM, TPM, and RPD quotas in Google AI Studio before sending live requests. Free-tier text may be used to improve Google's products. [Model pricing](https://aistudio.google.com/docs/models/gemini-embedding-2#pricing) ? [Project rate limits](https://aistudio.google.com/rate-limit)

### Migrate a populated simulation

Use a completed, inactive simulation as the source and a fresh folder as the destination. The migration sends the source's memory text to Google and requires live-call approval and a confirmed free-tier project.

```powershell
& .\.venv\Scripts\python.exe reverie/backend_server/migrate_embeddings.py environment/frontend_server/storage/old-run environment/frontend_server/storage/gemini-embedding-run
```

Migration deduplicates normalized memory text and validates all replacements before publishing a copy. Nodes, timestamps, descriptions, relationships, and replay files are copied unchanged. Empty seeds can be forked directly. Populated stores with missing or incompatible configuration require migration before loading.

Run the offline regression tests with `& .\.venv\Scripts\python.exe -m unittest discover -s reverie/backend_server -v`. See [PROJECT_STATUS.md](PROJECT_STATUS.md) for verification details.

## <img src="https://joonsungpark.s3.amazonaws.com:443/static/assets/characters/profile/Klaus_Mueller.png" alt="Generative Klaus">   Running a Simulation 
To run a new simulation, you will need to concurrently start two servers: the environment server and the agent simulation server.

### First live three-agent step in PowerShell

Confirm the project is still on the Free tier and check both models' remaining quotas in AI Studio. Choose local attempt caps below the available headroom. The first step may use several generation and embedding calls. A small cap can cause the step to roll back. [AI Studio project limits](https://aistudio.google.com/rate-limit)

1. Start Django in one PowerShell window from the checkout root.

   ```powershell
   Set-Location .\environment\frontend_server
   & ..\..\.venv\Scripts\python.exe .\manage.py runserver 127.0.0.1:8000
   ```

2. From the checkout root in the PowerShell window with the existing `GEMINI_API_KEY`, select your verified models and set the limits before starting the backend.

   ```powershell
   Set-Location .\reverie\backend_server
   if ([string]::IsNullOrWhiteSpace($env:GEMINI_API_KEY)) { throw "GEMINI_API_KEY is missing." }
   $env:GEMINI_MODEL = "gemini-3.5-flash-lite"
   $env:GEMINI_EMBEDDING_MODEL = "gemini-embedding-2"
   $env:GEMINI_EMBEDDING_DIMENSIONS = "768"
   foreach ($kind in 'GENERATION', 'EMBEDDING') {
       foreach ($limit in 'SESSION_REQUESTS', 'STEP_REQUESTS', 'RPM') {
           $name = "GEMINI_${kind}_$limit"
           $value = Read-Host "Enter $name (nonnegative integer)"
           if ($value -notmatch '^[0-9]+$') { throw "Invalid value for $name." }
           [Environment]::SetEnvironmentVariable($name, $value, 'Process')
       }
   }
   & ..\..\.venv\Scripts\python.exe .\reverie.py
   ```

3. At the two backend prompts, enter `base_the_ville_isabella_maria_klaus` as the source and an unused name such as `gemini-three-agent-first-step` as the new simulation. Open [the local simulator](http://127.0.0.1:8000/simulator_home), keep the tab open, and enter `run 1` at the backend prompt.
4. Read the step summary, enter `usage` for session totals, then enter `fin` to save and finish. If a hard limit stops the step, the summary retains the spent attempts and `fin` saves the last completed state. Check AI Studio usage and quota before considering another run.

### Reading prompt diagnostics

A successful HTTP request can still return unusable model text. The backend prints the prompt function, attempt number, and validation reason when the answer cannot be used. If validation runs out of attempts, it logs that it is using the prompt's fallback. Transport, quota, and local budget errors stop the step and trigger rollback. Use the existing `usage` command to see dispatched requests, and include the validation messages or traceback when reporting a problem.

### Map controls

The live simulator and standard replay show the simulation date and time above the map. The clock advances when a movement frame finishes. Each agent with a bundled sprite sheet uses their own directional appearance and walking animation.

- Scroll over the map to zoom around the pointer. Use **Zoom in** or **Zoom out** to zoom around the center of the view.
- Select **Fit entire map** to see the whole town or **Reset camera** to return to the original view.
- Click and drag the map or use the arrow keys to pan. Toggle **Show names** to display or hide the labels above the agents.

To check these controls against the saved live run, start only Django on loopback and open [gemini-second-live-02 replay at step 0](http://127.0.0.1:8000/replay/gemini-second-live-02/0/). Watch the clock change from `00:00:00` to `00:00:10` as the first frame finishes. Check the three appearances, then toggle names and try zooming and dragging while watching label alignment. Standard replay reads saved movement without posting environment updates.

The saved replay passed all eight manual browser checks covering map load, the three distinct appearances, name visibility and alignment during zoom and pan, fit, reset, and the clock transition. Sustained walking animations and extended autonomous runs still need manual verification.

### Resume the verified step-1 checkpoint

Use the PowerShell launch procedure above with the existing Gemini model, 768-dimensional embeddings, and current limits. At the backend prompts, enter `gemini-second-live-02` as the source and an unused name such as `gemini-second-live-02-resume-01` as the destination. Open the live simulator and confirm it shows February 13, 2023, 00:00:10. Enter `run 1`, capture the step output and `usage`, then enter `fin`. The new fork should contain `movement/1.json`, `environment/2.json`, and a checkpoint at step 2, 00:00:20. To review only this movement afterward, open standard replay for the new fork at step 1.

### API budgets and terminal summaries

Both `GEMINI_GENERATION_` and `GEMINI_EMBEDDING_` accept the following suffixes.

| Suffix | Scope |
| --- | --- |
| `SESSION_REQUESTS` | All dispatched attempts of that operation in this backend process |
| `STEP_REQUESTS` | All dispatched attempts of that operation for this simulation and step number, including earlier rolled-back tries in the same process |
| `RPM` | Dispatched attempts of that operation and model in the last 60 seconds |

An unset limit has no local cap. A zero limit blocks dispatch in that scope. Retries consume the same caps as first attempts. Cache hits consume no request budget. A positive RPM limit pauses until the oldest attempt leaves the rolling 60-second window. Session and step limits stop dispatch immediately. Request counters reset when the process exits, so these limits complement the project's quotas in AI Studio. The backend reports API-provided token counts when present and does not enforce a token or daily project cap.

### Step 4. Replaying a Simulation
You can replay a simulation that you have already run simply by having your environment server running and navigating to the following address in your browser: `http://localhost:8000/replay/<simulation-name>/<starting-time-step>`. Please make sure to replace `<simulation-name>` with the name of the simulation you want to replay, and `<starting-time-step>` with the integer time-step from which you wish to start the replay.

For instance, by visiting the following link, you will initiate a pre-simulated example, starting at time-step 1:  
[http://localhost:8000/replay/July1_the_ville_isabella_maria_klaus-step-3-20/1/](http://localhost:8000/replay/July1_the_ville_isabella_maria_klaus-step-3-20/1/)

### Step 5. Demoing a Simulation
You may have noticed that all character sprites in the replay look identical. We would like to clarify that the replay function is primarily intended for debugging purposes and does not prioritize optimizing the size of the simulation folder or the visuals. To properly demonstrate a simulation with appropriate character sprites, you will need to compress the simulation first. To do this, open the `compress_sim_storage.py` file located in the `reverie` directory using a text editor. Then, execute the `compress` function with the name of the target simulation as its input. By doing so, the simulation file will be compressed, making it ready for demonstration.

To start the demo, go to the following address on your browser: `http://localhost:8000/demo/<simulation-name>/<starting-time-step>/<simulation-speed>`. Note that `<simulation-name>` and `<starting-time-step>` denote the same things as mentioned above. `<simulation-speed>` can be set to control the demo speed, where 1 is the slowest, and 5 is the fastest. For instance, visiting the following link will start a pre-simulated example, beginning at time-step 1, with a medium demo speed:  
[http://localhost:8000/demo/July1_the_ville_isabella_maria_klaus-step-3-20/1/3/](http://localhost:8000/demo/July1_the_ville_isabella_maria_klaus-step-3-20/1/3/)

### Tips
Gemini quota errors can stop a run. The backend rolls back the failed step and lets you save the last completed state with `fin`.

## <img src="https://joonsungpark.s3.amazonaws.com:443/static/assets/characters/profile/Maria_Lopez.png" alt="Generative Maria">   Simulation Storage Location
All simulations that you save will be located in `environment/frontend_server/storage`, and all compressed demos will be located in `environment/frontend_server/compressed_storage`. 

## <img src="https://joonsungpark.s3.amazonaws.com:443/static/assets/characters/profile/Sam_Moore.png" alt="Generative Sam">   Customization

There are two ways to optionally customize your simulations. 

### Author and Load Agent History
First is to initialize agents with unique history at the start of the simulation. To do this, you would want to 1) start your simulation using one of the base simulations, and 2) author and load agent history. More specifically, here are the steps:

#### Step 1. Starting Up a Base Simulation 
There are two base simulations included in the repository: `base_the_ville_n25` with 25 agents, and `base_the_ville_isabella_maria_klaus` with 3 agents. Load one of the base simulations by following the steps until step 2 above. 

#### Step 2. Loading a History File 
Then, when prompted with "Enter option: ", you should load the agent history by responding with the following command:

    call -- load history the_ville/<history_file_name>.csv
Note that you will need to replace `<history_file_name>` with the name of an existing history file. There are two history files included in the repo as examples: `agent_history_init_n25.csv` for `base_the_ville_n25` and `agent_history_init_n3.csv` for `base_the_ville_isabella_maria_klaus`. These files include semicolon-separated lists of memory records for each of the agents—loading them will insert the memory records into the agents' memory stream.

#### Step 3. Further Customization 
To customize the initialization by authoring your own history file, place your file in the following folder: `environment/frontend_server/static_dirs/assets/the_ville`. The column format for your custom history file will have to match the example history files included. Therefore, we recommend starting the process by copying and pasting the ones that are already in the repository.

### Create New Base Simulations
For a more involved customization, you will need to author your own base simulation files. The most straightforward approach would be to copy and paste an existing base simulation folder, renaming and editing it according to your requirements. This process will be simpler if you decide to keep the agent names unchanged. However, if you wish to change their names or increase the number of agents that the Smallville map can accommodate, you might need to directly edit the map using the [Tiled](https://www.mapeditor.org/) map editor.


## <img src="https://joonsungpark.s3.amazonaws.com:443/static/assets/characters/profile/Eddy_Lin.png" alt="Generative Eddy">   Authors and Citation 

**Authors:** Joon Sung Park, Joseph C. O'Brien, Carrie J. Cai, Meredith Ringel Morris, Percy Liang, Michael S. Bernstein

Please cite our paper if you use the code or data in this repository. 
```
@inproceedings{Park2023GenerativeAgents,  
author = {Park, Joon Sung and O'Brien, Joseph C. and Cai, Carrie J. and Morris, Meredith Ringel and Liang, Percy and Bernstein, Michael S.},  
title = {Generative Agents: Interactive Simulacra of Human Behavior},  
year = {2023},  
publisher = {Association for Computing Machinery},  
address = {New York, NY, USA},  
booktitle = {In the 36th Annual ACM Symposium on User Interface Software and Technology (UIST '23)},  
keywords = {Human-AI interaction, agents, generative AI, large language models},  
location = {San Francisco, CA, USA},  
series = {UIST '23}
}
```

## <img src="https://joonsungpark.s3.amazonaws.com:443/static/assets/characters/profile/Wolfgang_Schulz.png" alt="Generative Wolfgang">   Acknowledgements

We encourage you to support the following three amazing artists who have designed the game assets for this project, especially if you are planning to use the assets included here for your own project: 
* Background art: [PixyMoon (@_PixyMoon\_)](https://twitter.com/_PixyMoon_)
* Furniture/interior design: [LimeZu (@lime_px)](https://twitter.com/lime_px)
* Character design: [ぴぽ (@pipohi)](https://twitter.com/pipohi)

In addition, we thank Lindsay Popowski, Philip Guo, Michael Terry, and the Center for Advanced Study in the Behavioral Sciences (CASBS) community for their insights, discussions, and support. Lastly, all locations featured in Smallville are inspired by real-world locations that Joon has frequented as an undergraduate and graduate student---he thanks everyone there for feeding and supporting him all these years.


