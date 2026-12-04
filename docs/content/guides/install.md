# Installation

## Requirements

Clak supports **Python 3.10–3.14**.

## Clak Installation

Clak is a Python library. Install it with any of the following methods.

Install with pip:

```bash
pip install mrjk.clak
```

Or with your project manager:

```bash
poetry add mrjk.clak
pdm add mrjk.clak
uv add mrjk.clak
```

For more options (git install, extras), see the
[detailed installation](../documentations/install.md) page.

Optional colored logs and colored `--help` (coloredlogs + rich):

```bash
pip install 'mrjk.clak[colors]'
```

Optional YAML config / `--format yaml`:

```bash
pip install 'mrjk.clak[config]'
```

Optional markdown / RST terminal rendering:

```bash
pip install 'mrjk.clak[markdown]'
pip install 'mrjk.clak[rst]'
```
