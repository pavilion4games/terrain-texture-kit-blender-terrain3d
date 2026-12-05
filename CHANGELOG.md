# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [2.0.0] - 2026-12-05

First public release. (1.x was an in-house tool for Material Maker exports.)

### Added
- Scans a folder for PBR texture sets by file name: ambientCG, Poly Haven, Megascans, Substance and similar naming.
- Packs each set into Terrain3D's two textures: albedo + height, and normal + AO + roughness.
- Fixes for common source differences: DirectX normals, gloss maps, depth maps (detected from the file name where possible).
- Preview quads at real Terrain3D scale with channel views (Lit, Albedo, Height, Rough, Normal, AO), and a blend test that mixes two textures like Terrain3D.
- Export at 1K, 2K or 4K as PNG (with Godot `.import` settings when inside a Godot project) or DDS (BC3 / DXT5 with mipmaps).

[2.0.0]: https://github.com/pavilion4games/terrain-texture-kit-blender-terrain3d/releases/tag/v2.0.0
