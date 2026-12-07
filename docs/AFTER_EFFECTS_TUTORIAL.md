# Samosa: After Effects quick tutorial

## Load a shot

1. Import footage and place it in a composition.
2. Select exactly one file-backed footage layer in the timeline.
3. Open **Window > Extensions (Legacy) > Samosa**.
4. Choose **Load selection**. Samosa loads only the selected layer's source-time In/Out interval and starts on the corresponding source frame.

The Samosa viewer is interactive. Use its timeline controls to move through source frames. The percentage button in the viewer corner cycles through 100%, 75%, and 50% display sizes.

## Select and track objects

Choose a segmentation model first. **SAM2 Base**, **SAM2 Large**, and **EfficientTAM** use point prompts and work through the regular Sammie runtime. **SAM 3.1** is optional and currently requires Windows with an NVIDIA CUDA backend.

For SAM 3.1, request access on the linked Hugging Face page. In Samosa, acknowledge the Meta SAM License, enter a Hugging Face read token, and choose **Install**. The token is used only by the setup process and is not saved. The gated checkpoint is roughly 3.5 GB, and the isolated environment requires additional disk space.

SAM 3.1 exposes four prompt modes:

| Mode | Interaction |
| --- | --- |
| Point | Click for an Include point; right-click or choose Exclude for a negative point. Additional points refine the same object. |
| Box | Drag one positive box around the object. |
| Text | Describe an object and choose Submit. Detected instances become separate Samosa objects. |
| Example | Drag Include and Exclude example boxes; multiple examples refine the request. |

After submitting any prompt, use **Track objects** to propagate its masks through the loaded trim. The resulting masks use the same downstream matting, removal, and output workflow as SAM 2.1.

1. Stay in **Object** mode and choose **Include**.
2. Click inside the subject. Add a few well-spaced points when one point is insufficient.
3. Choose **Exclude**, or right-click the viewer, to remove unwanted regions from the mask.
4. Use **+** to create another object. Each object's prompts and masks remain separate.
5. Choose **Track objects** to propagate masks through the shot.

Scrub the result. On a frame where the mask drifts, add Include or Exclude correction points and track again. **Clear tracking** removes propagated masks while retaining correction points; **Clear points** removes prompts.

## Refine the result

Use **Matting** when hair, motion blur, transparency, or soft edges need a refined alpha. Select the model and resolution, then choose **Run matting**. Alpha and Matte toggle the viewer preview.

### MatAnyone-E

For noncommercial matting on Windows NVIDIA, select **MatAnyone-E (noncommercial)**. On first use, review and accept the S-Lab license, then choose **Install MatAnyone-E**.

Select the object to matte and make sure it has a mask on frame 1 of the loaded trim. Add an Include point on that frame, or track the object back to it. Use **Combine all objects** to seed the matte from the union of their first-frame masks. MatAnyone-E propagates that seed itself at source resolution; it does not use later masks, the batch size, or the overlap setting. Select **Run matting**, then use the standard **Matting-Matte** or **Matting-Alpha** output.

### CorridorKey 2.0

For green- or blue-screen footage on Windows NVIDIA, select **CorridorKey 2.0**. On first use, review the linked Corridor Key Licence, acknowledge it, and choose **Install CorridorKey**. The source, model, and foundation assets are downloaded into an isolated runtime and are retained for later sessions.

Choose a CorridorKey hint mode:

| Hint | Behavior |
| --- | --- |
| Tracked masks | Uses the selected Samosa object's mask on every frame. Track the object first. This is the most controlled mode. |
| First-frame mask | Uses frame 1 as an initial subject hint and lets CorridorKey carry it through the shot. |
| Automatic key | Runs CorridorKey without Samosa masks for conventional green/blue-screen material. |

Use **Full** model scale for final output, or lower it for faster previews. **Low VRAM** reduces temporal working memory; **Frame independent** removes temporal carry and can reduce consistency. Despill affects the generated cutout color, not the alpha matte. **Combine all objects** unions Samosa's masks into one hint.

Use **Remove** when the selected object should be filled out of the shot. OpenCV is the lighter option; MiniMax Remover is model-based and has separate noncommercial license terms.

## Export back to After Effects

1. Open **Output**.
2. Select the output description, format, and one object or **All objects**.
3. The Name field defaults to the source filename stem. Edit it only when a different base name is needed.
4. Choose an export location or leave it on the default folder.
5. Choose **Export and add to comp**.

Samosa appends the selected object and output description automatically. For example, source `interview.mov`, object `Hero Person`, and `Matting-Matte` produce `interview_Hero_Person_matting_matte`. The result is imported above the selected layer, begins at that layer's In point, and inherits its positive time stretch and transform animation. Time-remapped and reverse-stretched layers must be precomposed or rendered before loading.

## Choosing an output

| Output | Use it for |
| --- | --- |
| Segmentation-Alpha | Fast hard-edged RGBA isolation |
| Segmentation-Matte | Grayscale segmentation mask |
| Segmentation-BGcolor | Subject over the configured background color |
| Matting-Alpha | Refined RGBA isolation with soft edges |
| Matting-Matte | Refined grayscale matte |
| Matting-BGcolor | Refined subject over a background color |
| CorridorKey-Cutout | CorridorKey's despilled RGBA cutout; EXR preserves scene-linear half-float pixels exactly |
| ObjectRemoval | Filled plate with the selected object removed |

For CorridorKey cutouts, use EXR for the highest-fidelity scene-linear round trip. PNG converts linear RGB to display sRGB. ProRes, FFV1, and VP9 are available for alpha-capable video output; H.264 and H.265 are rejected because they do not preserve the required alpha channel.

Model availability and commercial-use rights vary. Review [Third-party notices](../THIRD_PARTY_NOTICES.md) before selecting a production engine.
