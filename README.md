# Terrain Texture Kit: PBR textures → Terrain3D

A Blender extension (Blender 5.0+) that turns downloaded PBR ground textures into the packed textures
that Godot's [**Terrain3D**](https://github.com/TokisanGames/Terrain3D) needs, with a live preview.

Terrain3D doesn't take the usual 4–5 separate maps. It wants two images per texture:

| File | RGB | Alpha |
|---|---|---|
| `<name>_albedo_height` | albedo | height (white = high; drives blending between textures) |
| `<name>_normal_rough` | normal, OpenGL, with the AO packed in | roughness |

The add-on does that packing. When you export into a Godot project, it also writes the import
settings Terrain3D needs.

## Install

1. Download `terrain_tex_kit-<version>.zip` from the
   [latest release](https://github.com/pavilion4games/terrain-texture-kit-blender-terrain3d/releases/latest).
2. In Blender, go to **Edit › Preferences › Get Extensions › ⌄ › Install from Disk…** and pick the zip.
   Don't unzip it.

## What it reads

Any folder of standard PBR textures. It recognises the sets by file name:

| Source | Example |
|---|---|
| Poly Haven | `raw_wooden_floor_01_diff_2k.jpg`, `_nor_gl_2k.exr`, `_rough_2k.exr`, `_ao_2k.jpg`, `_disp_2k.png` (or `_arm_2k`) |
| ambientCG | `Ground054_2K-PNG_Color.png`, `_NormalGL`, `_Roughness`, `_AmbientOcclusion`, `_Displacement` |
| Megascans, Substance, others | `_Albedo` / `_BaseColor` / `_Diffuse`, `_Normal`, `_Roughness` / `_Gloss`, `_AO`, `_Height` |

- **Needed:** albedo.
- **Optional:**
  - normal (flat without one);
  - roughness (0.9 without one);
  - AO;
  - height (without one, the albedo brightness is used).
- **Formats:** PNG, JPG, EXR, TGA, TIFF.
- **Naming:** the map name must be the **last word** of the file name. Resolution and format words
  like `2K` or `PNG` are ignored.
- **Ignored maps:** metallic, specular and opacity, because Terrain3D doesn't use them.
- **Both normal types in the folder:** the OpenGL one is used.

## Use

Go to **3D Viewport › Sidebar (N) › T3D Kit**. Save the `.blend` first: paths are stored relative to it.

1. **Textures**: pick the folder and press **Scan**.
2. **Adjust**: pick a set in the list, or click its quad.
   - The box shows which file was found for each map.
   - **UV Scale**: one tile covers 1 / UV Scale metres. If the texture page says "2 m wide", use 0.5.
   - **DirectX Normal**: flips green. Ticked by itself when the file name says DX.
   - **Gloss Map**: inverts roughness. Ticked by itself for gloss / smoothness files.
   - **Invert Height**: for depth maps. Check the Height view: raised parts should be white.
3. **Preview**: **Build Preview** puts one 16 m quad per set in the scene, at Terrain3D scale.
   - The view buttons show what will be exported: Lit, Albedo, Height, Rough, Normal, AO.
   - **Blend Test** (closed by default) mixes two sets the way Terrain3D does. **Paint Blend** lets
     you paint where the second one goes.
4. **Export**:
   - **Folder**: put it inside your Godot project.
   - **Size**: 1K, 2K or 4K. Every texture is exported at the same size, as Terrain3D requires.
   - **Format**: PNG (recommended by Terrain3D) or DDS.
   - **Quality** (PNG only): Standard (DXT5) or High (BPTC, sharper, slower import).

## In Godot (Terrain3D)

Tested with Terrain3D 1.1.0 on Godot 4.7.

1. Let Godot import the new files.
2. Select the Terrain3D node. In the Terrain3D **Textures** list, add a texture and set:
   - **Albedo Texture**: `<name>_albedo_height`;
   - **Normal Texture**: `<name>_normal_rough`;
   - **UV Scale**: the value you used in Blender.

All textures in one Terrain3D must have the same size and format, so export them all with the same
settings.

## How the packing works

- **Height**: stretched so it uses the full 0..1 range (0.5th to 99.5th percentile), as the Terrain3D
  docs recommend for blending.
- **AO**: packed into the normal map's length (`normal × (√ao × 0.5 + 0.5)`), the same way Terrain3D's
  own channel packer does it. Terrain3D's shader reads it back. Its strength is the texture's
  **AO Strength** in Terrain3D.
- **PNG import settings** (the `.import` file next to each PNG):
  - VRAM Compressed, mipmaps on;
  - Normal Map **off** (it would throw away the alpha);
  - Fix Alpha Border **off** (it would recolour the albedo where the height is low).

  They're written only when the export folder is inside a Godot project. Otherwise set them in
  Godot's Import tab yourself and press **Reimport**.
- **DDS**: BC3 / DXT5 with a full mip chain, used by Godot as it is (desktop only).

## Build from source

The add-on lives in [`terrain_tex_kit/`](terrain_tex_kit/). To build the installable zip into `dist/`,
run either:

```
python build.py
```
```
blender --command extension build --source-dir terrain_tex_kit --output-dir dist
```

## Releasing

1. Bump `version` in `terrain_tex_kit/blender_manifest.toml` and add an entry to `CHANGELOG.md`.
2. Commit, then tag and push: `git tag v1.2.3 && git push origin v1.2.3`

The [Release workflow](.github/workflows/release.yml) builds the zip and attaches it to a GitHub
Release. The tag must match the manifest version.

## License

[GPL-3.0-or-later](LICENSE), as required for Blender add-ons. The textures you export are your own;
the license doesn't apply to them.
