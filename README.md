# Models for Beatbul

`clap2-medium-audio-uint8.onnx` is the audio part of [CLAP2-M](https://huggingface.co/laion/clap2-medium-audioxl-s1B) by LAION, licensed under the Apache License 2.0 (see `LICENSE`).

Changes made: the text part was left out, the input was fixed to 20 seconds of audio (32 kHz, 128 mel bands), the model was exported to ONNX, and its weights were quantized to 8 bits.

Beatbul downloads this file on first use. Do not rewrite this branch: the app refers to its commit.
