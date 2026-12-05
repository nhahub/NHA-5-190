# WARDIQ Studio — Image Asset Sources & Licence Manifest

All garment images bundled under `studio/backend/seed_assets/` and `studio/demo_upload_samples/` are local **demonstration fixtures** (zero expiring hotlinks, zero private user photos, and zero bulk research dataset commits). Every image below has been verified against WARDIQ Studio's real zero-shot CLIP garment presence detector (`openai/clip-vit-base-patch32@3d74acf9a28c`, threshold `>= 0.72`).

> **Scope distinction — Demonstration images vs. photographed real user products:**
> - **Section 1 (17 files)** consists of **AI-generated single-garment demonstration images** created specifically for Studio demos and sample-gallery testing. They are **not** photographs of real retail inventory or real user wardrobes.
> - **Section 2 (22 files)** consists of pre-existing team academic demonstration fixtures inherited from `main` @ `edf7261`.
> - Real user accounts upload their own photographed garments at runtime into private storage (`WARDIQ_STUDIO_STORAGE_DIR`, outside Git and outside the Docker image).

---

## 1. Newly Created Original Project Assets (`feat/studio-demo-experience`)

- **Creator / Source:** Generated specifically for the WARDIQ Studio project demonstration using Google Antigravity `image-generator` (isolated single-garment studio product photography, no third-party brands, logos, watermarks, or identifiable people).
- **Licence / Permission:** Original project-created demonstration assets permitted for reuse within the `nhahub/NHA-5-190` WARDIQ repository and local demonstrations.
- **Attribution Required:** None beyond noting project-generated demonstration photography (`WARDIQ Studio generated sample`).

| File Path | Garment Title | Category | Dimensions | CLIP Garment Confidence |
| --- | --- | --- | --- | ---: |
| `studio/backend/seed_assets/nadia_top_cream_knit.jpg` | Cream Ribbed Crewneck Sweater | `top` | `448×600` | `0.9998` |
| `studio/backend/seed_assets/nadia_top_navy_silk_shirt.jpg` | Navy Silk Button-Down Blouse | `top` | `448×600` | `0.9998` |
| `studio/backend/seed_assets/nadia_bottom_sand_chinos.jpg` | Sand Pleated Wide Trousers | `bottom` | `448×600` | `0.9999` |
| `studio/backend/seed_assets/tariq_top_chambray_shirt.jpg` | Indigo Chambray Work Shirt | `top` | `600×600` | `0.9997` |
| `studio/backend/seed_assets/tariq_top_olive_polo.jpg` | Olive Piqué Polo Shirt | `top` | `600×600` | `0.9985` |
| `studio/backend/seed_assets/tariq_bottom_charcoal_trousers.jpg` | Charcoal Twill Straight Trousers | `bottom` | `448×600` | `0.9988` |
| `studio/backend/seed_assets/tariq_outer_denim_jacket.jpg` | Washed Indigo Denim Trucker Jacket | `outerwear` | `600×600` | `0.9997` |
| `studio/backend/seed_assets/tariq_shoe_brown_derby.jpg` | Cognac Leather Derby Shoes | `footwear` | `600×600` | `0.9999` |
| `studio/backend/seed_assets/layla_dress_noir_evening.jpg` | Black Draped Satin Midi Dress | `one_piece` | `448×600` | `0.9995` |
| `studio/backend/seed_assets/layla_dress_burgundy_wrap.jpg` | Burgundy Pleated Wrap Dress | `one_piece` | `448×600` | `1.0000` |
| `studio/backend/seed_assets/layla_outer_black_blazer.jpg` | Tailored Black Double-Breasted Blazer | `outerwear` | `448×600` | `0.9998` |
| `studio/backend/seed_assets/layla_top_emerald_blouse.jpg` | Emerald Draped Silk Blouse | `top` | `600×600` | `0.9999` |
| `studio/backend/seed_assets/layla_shoe_white_sneakers.jpg` | Crisp White Canvas Low-Tops | `footwear` | `600×600` | `0.9999` |
| `studio/demo_upload_samples/leather_messenger_bag.jpg` | Espresso Leather Messenger Bag | `bag` | `600×600` | `0.9995` |
| `studio/demo_upload_samples/emerald_silk_blouse.jpg` | Emerald Draped Silk Blouse | `top` | `600×600` | `0.9999` |
| `studio/demo_upload_samples/white_canvas_sneakers.jpg` | Crisp White Canvas Low-Tops | `footwear` | `600×600` | `0.9999` |
| `studio/demo_upload_samples/burgundy_wrap_dress.jpg` | Burgundy Pleated Wrap Dress | `one_piece` | `448×600` | `1.0000` |

---

## 2. Pre-Existing Repository Studio Demo Assets (Inherited from `main` @ `edf7261`)

These 22 small single-garment assets were already committed to `studio/` in PR #43 (`nhahub/NHA-5-190`, commit `edf7261`) for local academic demonstration only.

- **Seed Assets (`studio/backend/seed_assets/`, 20 files):**
  - Nadia: `nadia_top_white_tee.jpg`, `nadia_top_blue_oxford.jpg`, `nadia_bottom_black_trousers.jpg`, `nadia_bottom_indigo_jeans.jpg`, `nadia_shoe_white_sneakers.jpg`, `nadia_shoe_black_loafers.jpg`, `nadia_bag_black_tote.jpg`
  - Tariq: `tariq_top_grey_knit.jpg`, `tariq_top_striped_tee.jpg`, `tariq_bottom_khaki_chinos.jpg`, `tariq_bottom_crop_denim.jpg`, `tariq_outer_army_jacket.jpg`, `tariq_shoe_canvas_sneakers.jpg`, `tariq_shoe_suede_boots.jpg`
  - Layla: `layla_top_white_blouse.jpg`, `layla_top_black_cashmere.jpg`, `layla_dress_emerald_midi.jpg`, `layla_outer_trench_coat.jpg`, `layla_shoe_heel_sandals.jpg`, `layla_bag_saffiano_crossbody.jpg`
- **Upload Samples (`studio/demo_upload_samples/`, 2 files):**
  - `camel_tailored_coat.jpg` (`outerwear`, CLIP `0.9996`)
  - `tailored_wide_trousers.jpg` (`bottom`, CLIP `0.9997`)
- **Attribution / Scope Note:** Inherited team academic demo fixtures from `nhahub/NHA-5-190` (`edf7261`). Not intended for commercial redistribution outside academic project demonstration.
