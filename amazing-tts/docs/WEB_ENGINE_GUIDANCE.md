# Archived guidance before the merge

The original AI-use project rules follow for historical reference. Current workspace instructions live in the root AGENTS.md.

# Amazing TTS workspace
All edits, environments, downloads, tests, and progress belong inside AI-use/amazing-tts/.
Do not modify repository-root files or windows12/. Normal Git metadata changes are allowed.
Read README.md and docs/HANDOFF.md before continuing. Keep checkpoints and make scoped commits.
Never commit API keys, scraped novel text, model weights, generated audio, or runtime databases.
Preserve raw chapter text. Validate exact source coverage before accepting any AI script.
Voice identity is immutable unless the user edits it. Unknown speakers must not be invented.
Every external attempt counts against the persisted quota, including retries and failed calls.
Never silently substitute models, summarize a chapter, or overwrite audio with unvalidated output.
Run pytest, CLI smoke checks, and relevant live checks; distinguish mocks from real generation.
