#!/usr/bin/env python3
"""Resume motion inference, reusing only chunks valid for the current TTF."""

if __package__:
    from .build_vf_gothic import stage_infer
else:
    from build_vf_gothic import stage_infer


if __name__ == "__main__":
    stage_infer()
