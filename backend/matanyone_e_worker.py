"""Run the released MatAnyone-E model on Samosa's numbered PNG frames."""

import argparse
import sys
import time
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--checkpoint", required=True, type=Path)
    parser.add_argument("--probe", action="store_true")
    parser.add_argument("--frames", type=Path)
    parser.add_argument("--mask", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--count", type=int, default=0)
    args = parser.parse_args()
    if not args.probe and (not all((args.frames, args.mask, args.output)) or args.count < 1):
        parser.error("A frame directory, first-frame mask, output and positive count are required")

    sys.path.insert(0, str(args.source.resolve()))
    import numpy as np
    import torch
    from PIL import Image
    from hydra import compose, initialize_config_dir
    from omegaconf import open_dict
    from matanyone_e.inference.inference_core import InferenceCore
    from matanyone_e.model.matanyone_e import MatAnyoneE

    if not torch.cuda.is_available():
        raise RuntimeError("MatAnyone-E requires a CUDA-capable NVIDIA GPU and current NVIDIA driver")
    torch.set_num_threads(2)
    device = torch.device("cuda")
    with initialize_config_dir(version_base="1.3", config_dir=str(args.source / "matanyone_e" / "config")):
        config = compose(config_name="eval_matanyone_config")
    # The complete checkpoint supplies both encoders; never download training backbones.
    with open_dict(config.model):
        config.model.pretrained_resnet = False
    model = MatAnyoneE(config, single_object=True).eval()
    weights = torch.load(args.checkpoint, map_location="cpu", weights_only=True)
    model.load_state_dict(weights, strict=True)
    del weights
    model.to(device)
    if args.probe:
        torch.cuda.synchronize()
        print("CUDA ready: " + torch.cuda.get_device_name(device), flush=True)
        return

    with Image.open(args.mask) as image:
        mask = np.array(image.convert("L"))
    processor = InferenceCore(model, cfg=config)
    args.output.mkdir(parents=True, exist_ok=True)
    start = time.perf_counter()
    with torch.inference_mode(), torch.autocast("cuda", dtype=torch.float16):
        for index in range(args.count):
            with Image.open(args.frames / ("%05d.png" % index)) as frame:
                rgb = np.array(frame.convert("RGB"))
            if rgb.shape[:2] != mask.shape:
                raise ValueError("Frame %d dimensions do not match the mask" % (index + 1))
            image = torch.from_numpy(rgb).to(device, dtype=torch.float32).permute(2, 0, 1).div_(255)
            if index == 0:
                processor.step(image, torch.from_numpy(mask).to(device, dtype=torch.float32), objects=[1])
                for _ in range(11):
                    probabilities = processor.step(image, first_frame_pred=True)
            else:
                probabilities = processor.step(image)
            matte = processor.output_prob_to_mask(probabilities).float().cpu().numpy()
            if matte.shape != mask.shape or not np.isfinite(matte).all():
                raise ValueError("Invalid matte at frame %d" % (index + 1))
            matte = np.rint(np.clip(matte, 0, 1) * 255).astype(np.uint8)
            Image.fromarray(matte).save(args.output / ("%05d.png" % index))
            print("frame %d" % (index + 1), flush=True)
    print("metrics %d %.3f" % (torch.cuda.max_memory_allocated(device), time.perf_counter() - start), flush=True)


if __name__ == "__main__":
    main()
