# Adding a custom ensemble

> ℹ️ **Translation notice (2026-07-04):** This document is an English translation of [`docs/de/Ensemble_hinzufuegen.md`](../de/Ensemble_hinzufuegen.md). For the authoritative German source, please refer to that file.

This guide explains how to create a new persona ensemble for Yul Yen's AI Orchestra. An ensemble bundles personas, their language-specific prompts, and optional media assets. You can tweak existing characters or introduce entirely new ones.

## Understand the directory layout

All ensembles live in [`ensembles/`](../../ensembles). A typical ensemble contains:

- `personas_base.yaml` – Global persona metadata (name, LLM options, defaults)
- `locales/<language>/personas.yaml` – Language-specific descriptions, prompts, and metadata
- `static/personas/<NAME>/{thumb.webp,full.webp}` – (optional) avatar images for the web UI

> 💡 Tip: The sample ensemble [`ensembles/examples/coding_team`](../../ensembles/examples/coding_team) shows a complete example structure with localization (de/en), avatar images and a shared model for the whole team (`default_model:`). Launch it via `python -m yulyen_ai -e examples/coding_team`.

## Step-by-step instructions

1. **Create a new folder**
   ```bash
   cp -r ensembles/classic ensembles/my_ensemble
   rm -rf ensembles/my_ensemble/locales/*
   ```
   Adjust the folder name (stick to lowercase letters plus `_` or `-`). Remove languages you do not plan to support.

2. **Update `personas_base.yaml`**
   - `default_model` (optional, top level next to `personas:`) sets the **ensemble's shared model**: orchestra, summary, guests and every persona without its own `model`. It wins over `core.model_name` unless the operator switches that off with `core.allow_ensemble_models: false`. See [One model for the whole ensemble](Features.md#one-model-for-the-whole-ensemble-default_model).
   - List every persona under `personas:`.
   - `name` must be unique and also matches the directory used for images.
   - `llm_options` overrides global defaults such as temperature, seed, or `num_ctx`.
   - `model` (optional) gives the persona **its own model for solo chats** (one-on-one). In the orchestra (Ask-All, AI dialog) it still plays on the shared model (`default_model` or `core.model_name`). See [Solo and Orchestra](Features.md#solo-and-orchestra).
   - `think: true` (optional, default `false`) lets the persona's model **think before answering**, wherever it speaks (solo, Ask-All, AI dialog); the summary and guests never think. The thinking is discarded, not shown, and the first character only arrives afterwards, often after half a minute or more. See [Letting a persona think](Features.md#letting-a-persona-think-think).
   - `defaults.featured: true` marks a persona as the default selection in the web UI.
   - `--doctor` reports any other key at this level as unknown (typos such as `thinking:`).

3. **Create locale files**
   - For each language you support, create a subfolder like `locales/en/`.
   - Add a `personas.yaml` file with this structure:
     ```yaml
     personas:
       LEAH:
         name: "LEAH"
         description: "Short blurb for the web UI"
         prompt: |-
           Multi-line system prompt …
     ```
   - Optional keys (e.g., `drink`, `greeting`) are forwarded to the UI unchanged.

4. **Add media (optional)**
   - Create `static/personas/<NAME>/` for every persona.
   - `thumb.webp` (square, ~256 px) is used in selection grids.
   - `full.webp` (larger, ~512–768 px) appears in the persona details view.
   - Stick to WebP for smaller files; other formats are not converted automatically.

5. **Test the ensemble**
   - Launch the project with the CLI flag:
     ```bash
     python -m yulyen_ai -e my_ensemble
     ```
   - Alternatively, set `ensemble: "my_ensemble"` in `config.yaml` if you prefer not to pass the flag. When both are set, `-e` wins.
   - Verify that all personas show up and answer in both terminal and web UI (if enabled).

6. **Run automated tests (optional)**
   - Execute `pytest` to ensure the existing test suite still passes.
   - For CI pipelines, consider switching to the dummy backend (`core.backend: "dummy"`).

## Time budget

| Variant | Estimated time | Notes |
| --- | --- | --- |
| Without AI image generation | ~45–90 minutes | Create structure, write prompts, run smoke tests |
| With AI image generation | ~60–120 minutes | Additional time for prompting, generation, touch-ups, and WebP conversion |

The estimates assume 3–4 personas. Complex storytelling prompts or manual image editing can extend the timeline.

## Additional tips

- Keep persona names consistent across `personas_base.yaml`, locale files, and image folders.
- Track changes with version control so prompt tweaks remain traceable.
- Document persona-specific specialities (e.g., extra tools or context sources) for future maintenance.
- Review safety settings (PII filter, prompt guard) when personas intentionally push boundaries.
