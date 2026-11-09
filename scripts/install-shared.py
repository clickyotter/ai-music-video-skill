#!/usr/bin/env python3
"""Connect a canonical shared checkout to Claude Code CLI and DSH."""
import os
from pathlib import Path


def install():
    source = Path(__file__).resolve().parents[1]
    canonical = Path.home() / '.agents/skills/ai-music-video'
    if not canonical.is_dir() or canonical.resolve() != source:
        raise SystemExit('Place this checkout at ~/.agents/skills/ai-music-video first.')
    if not (source / 'SKILL.md').is_file():
        raise SystemExit('Missing SKILL.md; no links created.')
    targets = [Path.home() / f'.{client}/skills/ai-music-video' for client in ('claude', 'dsh')]
    for target in targets:
        if target.is_symlink() and target.resolve() == source:
            continue
        if os.path.lexists(target):
            raise SystemExit(f'Conflicting entry: {target}; no links created.')
    for target in targets:
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.is_symlink():
            target.symlink_to(os.path.relpath(canonical, target.parent), target_is_directory=True)
        print(f'{target} -> {source}')
    print(f'Codex shared discovery: {canonical / "SKILL.md"}')


if __name__ == '__main__':
    install()
