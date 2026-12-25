# PR Arena checkpoint

[PR #55](https://github.com/Sanghvimanav/godot-hex-strategy-game/pull/55) trained the neural challenger from [Value Model Experiment #73](https://github.com/Sanghvimanav/godot-hex-strategy-game/actions/runs/33999970697). Downloading its retained artifact `9979426623` returned HTTP 404 during [PR #129](https://github.com/Sanghvimanav/godot-hex-strategy-game/pull/129).

The PR check now regenerates examples from that run's head `0e6e0242079d8210d73a9cd85c4611f51be2c914` with Godot 4.6.0. The generator and merger both come from the archived revision. The temporary scene keeps unit definitions in memory to avoid repeated loads. The four shards use the historical `diverse` preset, including training variants in the 510101–510802 range and policy replay seeds in 520101–520802. The generator never reads Arena evaluation games or human recordings.

From a checkout containing the historical commit, use Python 3.11 with CPU PyTorch and Godot 4.6.0 on PATH.

```sh
python -m ml.value_model.regenerate_arena_training artifacts/source/self_play
```

The local run produced 58 games, 55 labeled, zero failed and 652 examples. The unchanged 60-epoch CPU training command split these by base scenario into 506 training and 146 validation examples. The original artifact was unavailable, so byte identity with the old dataset is unverified. The checkpoint source identifies regenerated data. The four fast 2×2 neural versus handwritten tournament shards still share one trained checkpoint. Manual Arena checkpoint selection is unchanged.
