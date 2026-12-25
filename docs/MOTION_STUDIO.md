# Parlor Motion Studio

The desktop launcher opens /studio. That page runs a procedural example on a generic face. It never requests camera or microphone access. Select **Start live session** to enter Diagnostics at /, which requests media permission. The **3D avatar** uses pose and four action estimates. The camera overlay still uses the original landmarks. The reference face does not reconstruct a person's identity.

Drag or use arrow keys to turn the model. Use +, − and Home to zoom and reset. **Hybrid** lets you slide the surface and mesh boundary. **Scan** animates with the transport. Adjust any expression slider to pause and mix a pose. Hold **Compare** for a neutral reference. Use **Play** or move the playhead to return to the example.

## Choose a local engine

Run one of these commands from the project root between sessions. The selection is stored under the ignored models directory. Restart Parlor after a change. A running process keeps its current engine.

| Command in PowerShell | Result |
| --- | --- |
| `.\.venv\Scripts\python.exe src\parlor\engine.py fast` | Select the existing local E2B pair and request GPU offload. |
| `.\.venv\Scripts\python.exe src\parlor\engine.py quality --download` | Fetch missing E4B files once, check their SHA-256 digests, and select the pair. This step needs internet and about 6.15 GB of free space. |
| `.\.venv\Scripts\python.exe src\parlor\engine.py quality` | Verify and select previously installed E4B files offline. |
| `.\.venv\Scripts\python.exe src\parlor\engine.py configured` | Restore the original model and path settings. |

The Fast and Quality profiles each use a matched model and audio/vision projector. The original settings remain the default until a profile is selected. The environment variable LLAMA_SERVER_URL takes precedence, followed by PARLOR_ENGINE, then the saved profile. Both named profiles keep LLAMA_CTX when set and otherwise use 4096 tokens. The Quality profile lets llama.cpp distribute layers between CPU and GPU. File sizes alone do not predict GPU memory use. If the model fails to load or slows voice responses, select Fast and restart. There is no silent model change during a study.

[Google's pinned model revision](https://huggingface.co/google/gemma-4-E4B-it-qat-q4_0-gguf/tree/e998672c8018dd704e347d3b6843c112547244d1) supplies the weights. The download command fetches the model and projector only. A verification failure preserves the previous selection. The named profiles load local files at startup.

## Compare performance

1. With a single local model already running on port 8081, close any active session. Run `.\.venv\Scripts\python.exe scripts\bench_local_engine.py`. This uses loopback, discards one warm-up and measures five fixed text prompts. It sends no camera frames, audio, study data or conversation history.
2. Change profiles, restart, and repeat on the same power and GPU settings. Compare median first text and generation speed. Output lengths may differ.
3. For actual voice response, compare the same spoken prompts under the same conditions. Diagnostics reports the latest completed turn's first token, first generated audio and language model duration. These are server timings, excluding microphone capture and speaker playback.
4. Select and record a single model for calibration and validation. Evidence from E2B cannot establish E4B accuracy or latency. Recheck schema behavior and pilot thresholds after changing models.
