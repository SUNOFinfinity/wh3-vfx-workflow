# Third-Party Notices

## Bundled Components

### rpfm_lib_esf_wasm
- Location: `baker/csc_codec/vendor/esf/`
- Upstream: https://github.com/IMRZ/rpfm_lib_esf_wasm (commit `ca6977e5e89d72117a8da65a2a63d287d7e9f670`)
- License: MIT License (`Copyright (c) 2017-2023 Ismael Gutiérrez González`)
- Full license text: `baker/csc_codec/vendor/esf/LICENSE`
- File hashes & provenance: `baker/csc_codec/vendor/esf/provenance.json`

## Dependencies obtained separately

Only the codec listed above is vendored. The project's MIT license does not relicense the tools or inputs below. Keep the notices supplied with the distribution you use.

- Python environment: [NumPy](https://numpy.org/), [Pillow](https://python-pillow.org/) and [python-zstandard](https://github.com/indygreg/python-zstandard) are installed by pip from `requirements.txt` or a local wheel directory.
- Core tools: the installer can locate or download [DirectXTex / texconv](https://github.com/microsoft/DirectXTex) and [FFmpeg](https://ffmpeg.org/) ([Windows build](https://www.gyan.dev/ffmpeg/builds/)).
- Optional action tools: [RPFM CLI](https://github.com/Frodo45127/rpfm), [WH3 schema](https://github.com/Frodo45127/rpfm-schemas) and [AssetEditor](https://github.com/olekristianhomelien/TheAssetEditor). `-WithActionTools` checks local paths before requesting downloads.
- Optional HTML capture: `-WithHtmlTools` uses npm and the lockfile for [playwright-core](https://github.com/microsoft/playwright) 1.62.1 (Apache-2.0 per its package metadata). The dependency, browser and Node.js runtime are not bundled.
- Local runtimes and development tools: [ANGLE](https://github.com/google/angle), Windows Direct3D 11 and D3DCompiler, Edge, Node.js, Houdini, MSVC and Windows SDK are detected or configured as needed. No binaries from these installations are included.

## Game and source materials

The public catalog contains lookup identifiers, parameter types, slot names and routing metadata. The workflow reads game programs, material values, textures and host models from the user's own local Total War: WARHAMMER III installation. No official game files, donor packs, private mods, third-party shader libraries or compiled shader programs are distributed here.

The shader adapters and small procedural inputs under `skills/wh3-vfx-shader-port/assets/` are source examples. External programs, models, textures, references and donor packs are user inputs, not part of the examples. Use only inputs you are authorized to process. Check redistribution rights separately before sharing a generated pack, sample panel or capture.
